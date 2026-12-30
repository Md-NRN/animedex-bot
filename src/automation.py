import json
import re
import time
from datetime import datetime, timezone
from html import escape, unescape
from pathlib import Path

from googleapiclient.errors import HttpError

from . import config
from .blogger import (
    service,
    list_all_posts,
    update_post,
    create_post,
)
from .anilist import fetch_recent, fetch_upcoming, fetch_ongoing
from .writer import (
    generate_article,
    GeminiQuotaError,
    GeminiTransientError,
)
from .thumbnail import make_thumbnail, upload_to_cloudinary
from .upcoming_sync import sync_upcoming

class DailyRequestLimitReached(RuntimeError):
    """Raised when the bot reaches its own rolling 24-hour request cap."""


def norm(value):
    return re.sub(r"[^a-z0-9]+", " ", (value or "").lower()).strip()


def labels_for(status, anime_format=None, anime=None, extra_labels=None):
    if status == "RELEASING":
        labels = ["Anime", "Ongoing"]
    elif status == "FINISHED":
        labels = ["Anime", "Completed", "Finished"]
    elif anime_format == "MOVIE":
        labels = ["Anime", "Upcoming", "Theatrical"]
    else:
        labels = ["Anime", "Upcoming"]

    anime = anime or {}
    titles = anime.get("titles") or {}
    candidates = [
        anime.get("title"),
        titles.get("english"),
        titles.get("romaji"),
        titles.get("native"),
        *anime.get("genres", []),
        anime.get("season"),
        "Anime News",
        "Anime Release Date",
        *(extra_labels or []),
    ]

    for candidate in candidates:
        label = " ".join(str(candidate or "").split()).strip()
        if label and label.casefold() not in {
            existing.casefold() for existing in labels
        }:
            labels.append(label[:100])

    return labels


def should_update_live_post(old_html, new_html, old_labels, new_labels):
    labels_changed = sorted(old_labels) != sorted(new_labels)
    return (
        (config.AUTO_UPDATE_LIVE_POSTS or labels_changed)
        and (new_html != old_html or labels_changed)
    )


def anime_status(anime):
    return anime.get("status") or "NOT_YET_RELEASED"


def load_state():
    path = Path(config.STATE_FILE)

    if not path.exists():
        return {
            "request_timestamps": [],
            "pending_articles": {},
            "enriched_draft_ids": [],
            "thumbnail_urls": {},
        }

    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except Exception as error:
        raise RuntimeError(
            f"Cannot read checkpoint file {path}: {error}. "
            "Do not delete it; it contains quota history and pending work."
        ) from error

    if not isinstance(data, dict):
        raise RuntimeError(
            f"Checkpoint file {path} must contain a JSON object. "
            "Do not delete it; inspect or restore the file first."
        )

    data.setdefault("request_timestamps", [])
    data.setdefault("pending_articles", {})
    data.setdefault("enriched_draft_ids", [])
    data.setdefault("thumbnail_urls", {})

    if not isinstance(data["request_timestamps"], list):
        data["request_timestamps"] = []
    if not isinstance(data["pending_articles"], dict):
        data["pending_articles"] = {}
    if not isinstance(data["enriched_draft_ids"], list):
        data["enriched_draft_ids"] = []
    if not isinstance(data["thumbnail_urls"], dict):
        data["thumbnail_urls"] = {}

    # Store IDs as strings so comparisons are consistent.
    data["enriched_draft_ids"] = [
        str(post_id) for post_id in data["enriched_draft_ids"]
    ]

    return data


def save_state(state):
    path = Path(config.STATE_FILE)
    path.parent.mkdir(parents=True, exist_ok=True)

    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(
        json.dumps(state, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    temporary.replace(path)


def recent_request_timestamps(state):
    cutoff = time.time() - (24 * 60 * 60)
    timestamps = []

    for value in state.get("request_timestamps", []):
        try:
            timestamp = float(value)
        except (TypeError, ValueError):
            continue

        if timestamp > cutoff:
            timestamps.append(timestamp)

    timestamps.sort()
    state["request_timestamps"] = timestamps
    return timestamps


def reserve_gemini_request(state):
    timestamps = recent_request_timestamps(state)

    if len(timestamps) >= config.MAX_GEMINI_REQUESTS_24H:
        raise DailyRequestLimitReached(
            "The configured rolling 24-hour Gemini request limit "
            "has been reached."
        )

    # Reserve before sending the request so a timeout is still counted.
    timestamps.append(time.time())
    state["request_timestamps"] = timestamps
    save_state(state)

    print(
        "Gemini requests reserved in rolling 24h window:",
        len(timestamps),
        "/",
        config.MAX_GEMINI_REQUESTS_24H,
    )


def has_missing_info(html):
    """
    Heuristic only: enrich short drafts or drafts containing obvious
    placeholders. Successfully enriched drafts are separately tracked
    by enriched_draft_ids so intentional TBA values do not cause loops.
    """
    html = (html or "").lower()
    markers = ("tba", "to be announced", "not announced")
    return len(html) < 1800 or any(marker in html for marker in markers)


def needs_article_migration(html):
    html = html or ""
    if html.count('class="adw-seo-details"') != 1:
        return True
    if 'class="adw-featured-image"' not in html:
        return True

    heading_pattern = re.compile(r"<h2\b[^>]*>.*?</h2>", re.I | re.S)
    headings = list(heading_pattern.finditer(html))
    section_count = 0
    heading_keys = []
    for heading in headings:
        key = _section_key(heading.group())
        if key:
            heading_keys.append(key)
        if key == "overview":
            continue
        section_count += 1
        prefix = html[:heading.start()].rstrip()
        if section_count == 1:
            has_break = prefix.endswith("<!--more--></p>")
        else:
            has_break = bool(re.search(r"<hr\b[^>]*>\s*$", prefix, re.I))
        if not has_break:
            return True

    expected_order = [
        key
        for key in ("overview", *(key for key, _ in REQUIRED_SECTIONS))
        if key in heading_keys
    ]
    return (
        html.count("<!--more-->") != 1
        or heading_keys != expected_order
    )


def ensure_episode_tracker(html):
    start = "<!-- ADW:EPISODE_TRACKER_START -->"
    end = "<!-- ADW:EPISODE_TRACKER_END -->"
    heading_pattern = re.compile(r"<h2\b[^>]*>.*?</h2>", re.I | re.S)
    gallery_pattern = re.compile(
        r"<h2\b[^>]*>.*?screenshot\s*/\s*visual\s*gallery.*?</h2>",
        re.I | re.S,
    )
    headings = list(heading_pattern.finditer(html))
    episode_match = next(
        (
            heading
            for heading in headings
            if "episode release schedule"
            in re.sub(r"<[^>]+>", " ", heading.group()).casefold()
        ),
        None,
    )
    gallery_match = gallery_pattern.search(html)

    if episode_match and gallery_match and episode_match.start() > gallery_match.start():
        following_heading = next(
            (heading for heading in headings if heading.start() > episode_match.start()),
            None,
        )
        section_end = (
            following_heading.start()
            if following_heading
            else len(html)
        )
        gallery_section = html[gallery_match.start():episode_match.start()]
        episode_section = html[episode_match.start():section_end]
        html = (
            html[:gallery_match.start()]
            + episode_section
            + gallery_section
            + html[section_end:]
        )

    if start not in html or end not in html:
        html = html.replace(start, "").replace(end, "")
        episode_match = next(
            (
                heading
                for heading in heading_pattern.finditer(html)
                if "episode release schedule"
                in re.sub(r"<[^>]+>", " ", heading.group()).casefold()
            ),
            None,
        )
        tracker = start + end

        if episode_match:
            html = (
                html[:episode_match.end()]
                + tracker
                + html[episode_match.end():]
            )
        else:
            gallery_match = gallery_pattern.search(html)
            section = "<h2>📅 Episode Release Schedule</h2>" + tracker
            if gallery_match:
                html = html[:gallery_match.start()] + section + html[gallery_match.start():]
            else:
                html += section

    return html


def update_episode_block(html, anime):
    start = "<!-- ADW:EPISODE_TRACKER_START -->"
    end = "<!-- ADW:EPISODE_TRACKER_END -->"

    if start not in html or end not in html:
        return html

    html = ensure_episode_tracker(html)

    match = re.search(
        re.escape(start) + r"(.*?)" + re.escape(end),
        html,
        re.S,
    )
    existing_block = match.group(1) if match else ""

    rows = {}
    for row_html in re.findall(
        r"<tr\b[^>]*>(.*?)</tr>",
        existing_block,
        re.I | re.S,
    ):
        cells = re.findall(
            r"<t[dh]\b[^>]*>(.*?)</t[dh]>",
            row_html,
            re.I | re.S,
        )
        if len(cells) < 3:
            continue

        plain_cells = [
            re.sub(r"<[^>]+>", " ", cell).strip()
            for cell in cells[:3]
        ]
        episode_match = re.search(r"\d+", plain_cells[0])
        if episode_match:
            rows[int(episode_match.group())] = (
                plain_cells[1],
                plain_cells[2],
            )

    episode = anime.get("next_episode") or {}
    status = anime.get("status")
    next_number = episode.get("episode")

    try:
        next_number = int(next_number) if next_number is not None else None
    except (TypeError, ValueError):
        next_number = None

    if status == "RELEASING" and next_number:
        for number in range(1, next_number):
            rows.setdefault(number, ("TBA", "Released"))

        for number, (release_date, _) in list(rows.items()):
            if number < next_number:
                rows[number] = (release_date, "Released")

        airing_at = episode.get("airingAt")
        try:
            release_date = datetime.fromtimestamp(
                int(airing_at),
                tz=timezone.utc,
            ).strftime("%B %d, %Y")
        except (TypeError, ValueError, OSError):
            release_date = "TBA"

        rows[next_number] = (release_date, "Upcoming")
    elif status == "FINISHED":
        total = anime.get("episodes")
        try:
            total = int(total) if total is not None else None
        except (TypeError, ValueError):
            total = None

        if total:
            for number in range(1, total + 1):
                rows.setdefault(number, ("TBA", "Released"))
        for number, (release_date, _) in list(rows.items()):
            rows[number] = (release_date, "Released")
        if total:
            rows.setdefault(total, ("TBA", "Released"))

    if not rows:
        rows[0] = ("TBA", "Not announced")

    table_rows = "".join(
        "<tr>"
        f"<td>Episode {number if number else 'TBA'}</td>"
        f"<td>{escape(release_date)}</td>"
        f"<td>{escape(episode_status)}</td>"
        "</tr>"
        for number, (release_date, episode_status) in sorted(rows.items())
    )
    body = (
        '<table border="1" cellpadding="8" cellspacing="0" '
        'style="border-collapse:collapse;width:100%">'
        "<thead><tr><th>Episode</th><th>Release Date (UTC)</th>"
        "<th>Status</th></tr></thead>"
        f"<tbody>{table_rows}</tbody></table>"
    )

    pattern = re.escape(start) + r".*?" + re.escape(end)
    replacement = start + body + end

    return re.sub(
        pattern,
        lambda _: replacement,
        html,
        count=1,
        flags=re.S,
    )


def format_section_breaks(content):
    heading_pattern = re.compile(
        r"(?:(?:<p>\s*<!--more-->\s*</p>|<hr\b[^>]*>)\s*)*"
        r"(<h2\b[^>]*>.*?</h2>)",
        re.I | re.S,
    )

    section_count = 0

    def add_break(match):
        nonlocal section_count
        heading = match.group(1)
        heading_text = re.sub(r"<[^>]+>", " ", heading).strip().casefold()
        if "anime overview" in heading_text:
            return heading
        section_count += 1
        separator = (
            "<p><!--more--></p>"
            if section_count == 1
            else "<hr />"
        )
        return separator + heading

    return heading_pattern.sub(add_break, content)


REQUIRED_SECTIONS = (
    ("introduction", "📖 Introduction"),
    ("story", "📜 Story Overview"),
    ("characters", "👥 Main Characters"),
    ("cast", "🎙️ Voice Actors and Cast"),
    ("animation", "🎨 Animation and Visual Style"),
    ("episodes", "📅 Episode Release Schedule"),
    ("gallery", "🖼️ Screenshot / Visual Gallery"),
    ("dub", "🗣️ Dub Status"),
    ("streaming", "📺 Streaming"),
    ("future", "🗓️ Upcoming Episodes and Future Projects"),
    ("ratings", "⭐ Ratings and Review"),
    ("reaction", "💬 Fan Reaction and Commentary Review"),
    ("final", "🏁 Final Thoughts"),
    ("faqs", "❓ FAQs"),
)


def _heading_text(heading):
    return unescape(re.sub(r"<[^>]+>", " ", heading)).casefold().strip()


def _section_key(heading):
    text = _heading_text(heading)
    if "anime overview" in text:
        return "overview"
    if "future" in text or "upcoming" in text or "next season" in text:
        return "future"
    if "episode" in text or "schedule" in text:
        return "episodes"
    if "screenshot" in text or "visual gallery" in text or "visual showcase" in text:
        return "gallery"
    if "dub" in text or "voice track" in text:
        return "dub"
    if "streaming" in text or "where to watch" in text:
        return "streaming"
    if "fan reaction" in text or "commentary" in text:
        return "reaction"
    if "rating" in text or "review" in text or "popularity" in text:
        return "ratings"
    if "final thought" in text or "conclusion" in text:
        return "final"
    if "faq" in text or "frequently asked" in text:
        return "faqs"
    if "character" in text or "cast" in text or "voice actor" in text:
        return "cast" if "voice" in text or "cast" in text else "characters"
    if "animation" in text or "visual style" in text or "sound" in text:
        return "animation"
    if "story" in text or "plot" in text or "synopsis" in text:
        return "story"
    if "introduction" in text or text.startswith("intro"):
        return "introduction"
    return None


def _date_label(date_data):
    if not isinstance(date_data, dict) or not date_data.get("year"):
        return ""
    try:
        year = int(date_data["year"])
        month = int(date_data.get("month") or 1)
        day = int(date_data.get("day") or 1)
        value = datetime(year, month, day)
    except (TypeError, ValueError):
        return ""

    if date_data.get("day"):
        return value.strftime("%B %d, %Y")
    if date_data.get("month"):
        return value.strftime("%B %Y")
    return str(year)


def _overview_html(anime, existing_overview=""):
    titles = anime.get("titles") or {}
    start = _date_label(anime.get("start_date"))
    end = _date_label(anime.get("end_date"))
    if start and end:
        original_run = f"{start} – {end}"
    else:
        original_run = start or end or "Not confirmed"

    episodes = anime.get("episodes")
    episodes = f"{episodes} Episodes" if episodes else "Not confirmed"
    genres = ", ".join(anime.get("genres") or []) or "Not confirmed"
    fields = (
        ("Japanese Title", titles.get("native") or "Not confirmed"),
        ("English Title", titles.get("english") or anime.get("title") or "Not confirmed"),
        ("Author / Original Creator", anime.get("author") or "Not confirmed"),
        ("Studio", anime.get("studio") or "Not confirmed"),
        ("Original Run", original_run),
        ("Episodes", episodes),
        ("Genres", genres),
    )
    rows = "".join(
        f"<tr><th>{escape(label)}</th><td>{escape(str(value))}</td></tr>"
        for label, value in fields
    )
    lead = re.sub(r"<(?:ul|ol)\b[^>]*>.*?</(?:ul|ol)>", "", existing_overview, flags=re.I | re.S)
    lead = re.sub(r"<table\b[^>]*>.*?</table>", "", lead, flags=re.I | re.S)
    if not lead.strip():
        lead = (
            f"<p><strong>{escape(anime.get('title') or 'Anime')}</strong> "
            "anime overview and verified production details.</p>"
        )
    return lead + (
        '<table border="1" cellpadding="8" cellspacing="0" '
        'style="border-collapse:collapse;width:100%">'
        f"<tbody>{rows}</tbody></table>"
    )


def format_article_sections(content, anime):
    content = (content or "").replace("<!--more-->", "")
    content = re.sub(
        r'<div\b[^>]*class=["\'][^"\']*adw-seo-details[^"\']*["\'][^>]*>.*?</div>',
        "",
        content or "",
        flags=re.I | re.S,
    )
    content = re.sub(r"<hr\b[^>]*>", "", content, flags=re.I)
    heading_pattern = re.compile(r"<h2\b[^>]*>.*?</h2>", re.I | re.S)
    headings = list(heading_pattern.finditer(content))
    prefix = content[:headings[0].start()] if headings else content
    sections = {}

    for index, heading in enumerate(headings):
        section_end = (
            headings[index + 1].start()
            if index + 1 < len(headings)
            else len(content)
        )
        key = _section_key(heading.group())
        if key and key not in sections:
            sections[key] = content[heading.end():section_end].strip()

    overview = sections.get("overview", "")
    rendered = [
        "<h2>💧 Anime Overview</h2>" + _overview_html(anime, overview)
    ]
    fallback = (
        "<p>No verified information is available in the current source "
        "data. This section will be updated when reliable details are "
        "confirmed.</p>"
    )

    for key, heading in REQUIRED_SECTIONS:
        body = sections.get(key, "")
        if key == "episodes":
            body = ensure_episode_tracker(
                f"<h2>{heading}</h2>{body}"
            )
            match = heading_pattern.search(body)
            body = body[match.end():] if match else body
        if not body:
            body = fallback
        rendered.append(f"<h2>{heading}</h2>{body}")

    return format_section_breaks(prefix + "".join(rendered))


def _slugify(value):
    return re.sub(r"[^a-z0-9]+", "-", (value or "").lower()).strip("-")


def thumbnail_cache_key(anime_id):
    return f"{anime_id}:layout-v2"


def add_featured_image(content, title, image_url):
    if not image_url:
        return content

    heading = re.search(r"<h2\b", content, re.I)
    if heading:
        prefix, remainder = content[:heading.start()], content[heading.start():]
    else:
        prefix, remainder = content, ""

    prefix = re.sub(
        r'<div\b[^>]*class=["\'][^"\']*separator[^"\']*["\'][^>]*>.*?</div>',
        "",
        prefix,
        flags=re.I | re.S,
    )
    prefix = re.sub(
        r'<div\b[^>]*class=["\'][^"\']*adw-featured-image[^"\']*["\'][^>]*>.*?</div>',
        "",
        prefix,
        flags=re.I | re.S,
    )
    safe_title = escape(title, quote=True)
    image_html = (
        '<div class="adw-featured-image">'
        f'<img src="{escape(image_url, quote=True)}" '
        f'alt="{safe_title} anime thumbnail" '
        'width="1200" height="630" '
        'style="max-width:100%;height:auto" />'
        '</div>'
    )
    return image_html + prefix + remainder


def get_thumbnail_url(anime_data, state):
    anime_id = str(anime_data["anilist_id"])
    thumb_path = f"output/thumbnails/{anime_id}.jpg"
    make_thumbnail(
        anime_data["title"],
        anime_data["status"],
        anime_data["season"],
        anime_data["studio"],
        thumb_path,
        anime_data.get("cover_image", ""),
    )

    cache_key = thumbnail_cache_key(anime_id)
    thumb_url = state["thumbnail_urls"].get(cache_key, "")
    if thumb_url:
        print("[CLOUDINARY] Reusing current-layout thumbnail.")
        return thumb_url

    try:
        thumb_url = upload_to_cloudinary(thumb_path)
    except Exception as error:
        print(
            "[CLOUDINARY] Unexpected upload error; continuing without thumbnail:",
            error,
        )
        return ""

    if thumb_url:
        state["thumbnail_urls"][cache_key] = thumb_url
        save_state(state)
    else:
        print(
            "[CLOUDINARY] Thumbnail was generated locally but "
            "could not be uploaded; continuing without thumbnail."
        )

    return thumb_url


def add_seo_details(article, anime):
    title = article.get("title") or anime.get("title") or "Anime"
    slug = _slugify(title) or "anime"
    labels = article.get("labels") or []
    labels_text = ", ".join(str(label) for label in labels)
    description = article.get("search_description") or ""

    gallery_items = [
        ("anime poster", "anime-poster"),
        ("character visual", "character-visual"),
        ("main characters", "main-characters"),
        ("promotional artwork", "promotional-artwork"),
        ("trailer screenshot", "trailer-screenshot"),
    ]
    gallery_alt_text = " | ".join(
        f"{title} {description} ({slug}-{filename}.jpg)"
        for description, filename in gallery_items
    )

    details = (
        '<div class="adw-seo-details">'
        "<h2>🔎 SEO Details</h2>"
        "<p>Copy these into Blogger post settings, then delete this "
        "whole box before publishing.</p>"
        f"<p><strong>SEO Title:</strong> {escape(title)}</p>"
        f"<p><strong>Custom Permalink:</strong> {escape(slug)}</p>"
        f"<p><strong>Search Description:</strong> "
        f"{escape(description)}</p>"
        f"<p><strong>Labels (already added):</strong> "
        f"{escape(labels_text)}</p>"
        "<p><strong>Suggested Internal Links:</strong> previous season, "
        "sequel, similar-genre anime, recommendation lists</p>"
        f"<p><strong>Featured Image Alt Text:</strong> "
        f"{escape(title)} anime thumbnail</p>"
        f"<p><strong>Gallery Alt Text / Filenames:</strong> "
        f"{escape(gallery_alt_text)}</p>"
        "</div>"
    )

    content = article.get("content", "") or ""
    content = re.sub(
        r'<div\b[^>]*class=["\'][^"\']*adw-seo-details[^"\']*["\'][^>]*>.*?</div>',
        "",
        content,
        flags=re.I | re.S,
    )
    return format_section_breaks(content + details)


def build_anime_data(anime):
    titles = anime.get("title") or {}

    title = (
        titles.get("english")
        or titles.get("romaji")
        or titles.get("native")
        or "Untitled Anime"
    )

    studio_nodes = (anime.get("studios") or {}).get("nodes") or []
    studio = (
        studio_nodes[0].get("name", "TBA")
        if studio_nodes
        else "TBA"
    )

    season = (
        f"{anime.get('season') or 'TBA'} "
        f"{anime.get('seasonYear') or ''}"
    ).strip()
    staff_edges = (anime.get("staff") or {}).get("edges") or []
    creator = next(
        (
            edge.get("node", {}).get("name", {}).get("full")
            for edge in staff_edges
            if any(
                marker in (edge.get("role") or "").lower()
                for marker in ("original", "creator", "author")
            )
            and edge.get("node", {}).get("name", {}).get("full")
        ),
        "",
    )

    return {
        "anilist_id": anime["id"],
        "title": title,
        "titles": titles,
        "cover_image": (
            (anime.get("coverImage") or {}).get("extraLarge")
            or (anime.get("coverImage") or {}).get("large")
            or ""
        ),
        "status": anime_status(anime),
        "format": anime.get("format"),
        "season": season,
        "episodes": anime.get("episodes"),
        "description": anime.get("description"),
        "studio": studio,
        "author": creator,
        "genres": anime.get("genres") or [],
        "site_url": anime.get("siteUrl"),
        "next_episode": anime.get("nextAiringEpisode"),
        "start_date": anime.get("startDate"),
        "end_date": anime.get("endDate"),
    }


def generate_with_checkpoint(state, anime, existing_html=""):
    return generate_article(
        anime,
        existing_html,
        before_request=lambda: reserve_gemini_request(state),
    )


def fetch_all_blog_posts(api):
    """Fetch all post statuses that this bot may need to inspect."""
    posts_by_id = {}

    for post_status in ("LIVE", "DRAFT", "SCHEDULED"):
        for post in list_all_posts(api, status=post_status):
            post_id = str(post.get("id", ""))
            if post_id:
                posts_by_id[post_id] = post

    return list(posts_by_id.values())


def add_post_to_index(index, post):
    key = norm(post.get("title", ""))
    if key:
        index.setdefault(key, []).append(post)


def find_matching_posts(index, anime_data):
    titles = anime_data.get("titles") or {}
    aliases = {
        norm(value)
        for value in (
            anime_data.get("title"),
            titles.get("english"),
            titles.get("romaji"),
            titles.get("native"),
        )
        if value
    }
    matches = {
        str(post.get("id")): post
        for alias in aliases
        for post in index.get(alias, [])
        if post.get("id")
    }
    title_suffixes = (
        "anime",
        "complete",
        "full",
        "overview",
        "guide",
        "story",
        "characters",
        "review",
        "episode",
        "cast",
        "release",
    )
    for key, posts in index.items():
        for alias in aliases:
            if not key.startswith(alias + " "):
                continue
            suffix = key[len(alias):].strip()
            if not suffix.startswith(title_suffixes):
                continue
            for post in posts:
                post_id = str(post.get("id", ""))
                if post_id:
                    matches[post_id] = post

    return list(matches.values())


def run():
    config.validate()
    state = load_state()

    api = service()
    posts = fetch_all_blog_posts(api)

    index = {}
    for post in posts:
        add_post_to_index(index, post)

    anime_list = fetch_recent()
    try:
        upcoming_list = fetch_upcoming()
    except Exception as error:
        print(
            "[ANILIST] Upcoming query failed; using recent records only:",
            error,
        )
        upcoming_list = []
    try:
        ongoing_list = fetch_ongoing()
    except Exception as error:
        print(
            "[ANILIST] Ongoing query failed; using recent records only:",
            error,
        )
        ongoing_list = []
    recent_ids = {
        str(anime.get("id"))
        for anime in anime_list
        if anime.get("id")
    }
    anime_by_id = {
        str(anime.get("id")): anime
        for anime in anime_list + upcoming_list + ongoing_list
        if anime.get("id")
    }
    sync_anime = list(anime_by_id.values())

    try:
        sync_upcoming(
            sync_anime,
            state,
            save_state,
        )
    except Exception as error:
        print(
            "[UPCOMING] Sync failed. "
            "Continuing Blogger automation:",
            error,
        )

    Path("output/thumbnails").mkdir(parents=True, exist_ok=True)

    processed = 0
    drafts_created = 0
    drafts_updated = 0
    draft_candidates_seen = set()
    gemini_limit_reached = False
    draft_creation_blocked = False

    for anime in anime_list + ongoing_list:
            anime_data = build_anime_data(anime)

            anime_id = str(anime_data["anilist_id"])
            title = anime_data["title"]
            status = anime_data["status"]
            key = norm(title)

            # Prevent duplicate handling of the same normalized title
            # within one AniList response/run.
            if key in draft_candidates_seen:
                print(f"Skipping repeated AniList title in this run: {title}")
                continue
            draft_candidates_seen.add(key)

            matches = find_matching_posts(index, anime_data)
            new_labels = labels_for(
                status,
                anime_data.get("format"),
                anime_data,
            )

            # Existing Blogger post(s).
            if matches:
                for post in matches:
                    post_status = (post.get("status") or "").upper()
                    post_id = str(post.get("id", ""))
                    html = post.get("content", "") or ""

                    if not post_id:
                        continue

                    # Only LIVE posts can be automatically updated here.
                    if post_status == "LIVE":
                        updated_html = update_episode_block(html, anime_data)
                        old_labels = post.get("labels", []) or []

                        if should_update_live_post(
                            html,
                            updated_html,
                            old_labels,
                            new_labels,
                        ):
                            try:
                                update_post(
                                    api,
                                    post["id"],
                                    post.get("title", title),
                                    updated_html,
                                    new_labels,
                                    False,
                                )
                            except HttpError as error:
                                print(
                                    "[BLOGGER] Live post update failed:",
                                    post.get("title", title),
                                    "HTTP",
                                    error.resp.status,
                                )
                        continue

                    # Do not treat scheduled posts as drafts.
                    if post_status != "DRAFT":
                        continue

                    # Enrich a draft only once after a successful real update.
                    if (
                        config.AUTO_FILL_OLD_DRAFTS
                        and drafts_updated < config.MAX_DRAFT_UPDATES_PER_RUN
                        and (
                            has_missing_info(html)
                            or needs_article_migration(html)
                        )
                        and post_id not in state["enriched_draft_ids"]
                    ):
                        pending_key = "draft:" + post_id
                        article = state["pending_articles"].get(pending_key)

                        if article is None:
                            article = state["pending_articles"].get(
                                "new:" + anime_id
                            )

                        if article is None and gemini_limit_reached:
                            print(
                                "[GEMINI] Skipping draft migration after "
                                "the request limit was reached:",
                                title,
                            )
                            continue

                        if article is None:
                            try:
                                article = generate_with_checkpoint(
                                    state,
                                    anime_data,
                                    html,
                                )
                                state["pending_articles"][pending_key] = article
                                save_state(state)
                            except DailyRequestLimitReached as error:
                                gemini_limit_reached = True
                                print("[GEMINI] Skipping draft migration:", error)
                                continue
                            except GeminiQuotaError as error:
                                gemini_limit_reached = True
                                print("[GEMINI] Skipping draft migration:", error)
                                continue
                            except GeminiTransientError as error:
                                print(
                                    "[GEMINI] Skipping draft enrichment:",
                                    title,
                                    "-", error,
                                )
                                continue

                        article["labels"] = labels_for(
                            status,
                            anime_data.get("format"),
                            anime_data,
                            article.get("labels"),
                        )
                        article["content"] = update_episode_block(
                            format_article_sections(
                                article.get("content", ""),
                                anime_data,
                            ),
                            anime_data,
                        )
                        thumb_url = get_thumbnail_url(anime_data, state)
                        article["content"] = add_featured_image(
                            article["content"],
                            title,
                            thumb_url,
                        )
                        article["content"] = add_seo_details(article, anime_data)
                        try:
                            update_post(
                                api,
                                post["id"],
                                article["title"],
                                article["content"],
                                article.get("labels", new_labels),
                                True,
                            )
                        except HttpError as error:
                            print(
                                "[BLOGGER] Draft migration failed:",
                                title,
                                "HTTP",
                                error.resp.status,
                            )
                            continue
                        drafts_updated += 1

                        # update_post returns None in DRY_RUN mode.
                        # Only mark enriched after a real Blogger update.
                        if not config.DRY_RUN:
                            state["pending_articles"].pop(pending_key, None)
                            if post_id not in state["enriched_draft_ids"]:
                                state["enriched_draft_ids"].append(post_id)
                            save_state(state)

                processed += 1
                continue

            if anime_id not in recent_ids:
                processed += 1
                continue

            # New anime candidate: create a Blogger Draft, never publish.
            if drafts_created >= config.MAX_DRAFTS_PER_RUN:
                print(
                    "Per-run draft limit reached. "
                    "Remaining new drafts will be checked next run."
                )
                processed += 1
                continue

            if draft_creation_blocked:
                processed += 1
                continue

            pending_key = "new:" + anime_id
            article = state["pending_articles"].get(pending_key)

            if article is None and gemini_limit_reached:
                processed += 1
                continue

            if article is None:
                try:
                    article = generate_with_checkpoint(state, anime_data)
                    # Save generated content before attempting Blogger insertion.
                    state["pending_articles"][pending_key] = article
                    save_state(state)
                except DailyRequestLimitReached as error:
                    gemini_limit_reached = True
                    print("[GEMINI] Skipping new draft:", title, "-", error)
                    processed += 1
                    continue
                except GeminiQuotaError as error:
                    gemini_limit_reached = True
                    print("[GEMINI] Skipping new draft:", title, "-", error)
                    processed += 1
                    continue
                except GeminiTransientError as error:
                    print(
                        "[GEMINI] Skipping new draft:",
                        title,
                        "-", error,
                    )
                    processed += 1
                    continue

            article["labels"] = labels_for(
                status,
                anime_data.get("format"),
                anime_data,
                article.get("labels"),
            )
            article["content"] = update_episode_block(
                format_article_sections(article.get("content", ""), anime_data),
                anime_data,
            )
            article["content"] = add_seo_details(article, anime_data)

            content = add_featured_image(
                article["content"],
                title,
                get_thumbnail_url(anime_data, state),
            )

            try:
                create_post(
                    api,
                    article["title"],
                    content,
                    article.get("labels", new_labels),
                )
            except HttpError as error:
                draft_creation_blocked = True
                print(
                    "[BLOGGER] Draft creation failed; keeping generated "
                    "article cached:",
                    title,
                    "HTTP",
                    error.resp.status,
                )
                processed += 1
                continue

            drafts_created += 1
            processed += 1

            # In DRY_RUN mode keep the cached article for a later real run.
            if not config.DRY_RUN:
                state["pending_articles"].pop(pending_key, None)
                save_state(state)

    print(
        f"Processed {processed} anime candidates. "
        f"New draft candidates: {drafts_created}. "
        f"Existing drafts updated: {drafts_updated}."
    )

    save_state(state)
    recent = recent_request_timestamps(state)
    print(
        "Gemini requests in rolling 24 hours:",
        len(recent),
        "/",
        config.MAX_GEMINI_REQUESTS_24H,
    )
