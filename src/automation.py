import json
import re
import time
from html import escape
from pathlib import Path

from . import config
from .blogger import (
    service,
    list_all_posts,
    update_post,
    create_post,
)
from .anilist import fetch_recent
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


def labels_for(status, anime_format=None):
    if status == "RELEASING":
        return ["Anime", "Ongoing"]

    if status == "FINISHED":
        return ["Anime", "Completed", "Finished"]

    if anime_format == "MOVIE":
        return ["Anime", "Upcoming", "Theatrical"]

    return ["Anime", "Upcoming"]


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


def update_episode_block(html, anime):
    start = "<!-- ADW:EPISODE_TRACKER_START -->"
    end = "<!-- ADW:EPISODE_TRACKER_END -->"

    if start not in html or end not in html:
        return html

    episode = anime.get("next_episode") or {}
    status = anime.get("status")

    if status == "RELEASING" and episode:
        body = (
            "<p><b>Next episode:</b> "
            f"Episode {episode.get('episode', 'TBA')}."
            "</p>"
        )
    elif status == "FINISHED":
        total = anime.get("episodes") or "TBA"
        body = (
            "<p><b>Status:</b> Completed / Finished. "
            f"Listed episode count: {total}.</p>"
        )
    else:
        body = (
            "<p><b>Status:</b> Upcoming. "
            "Release schedule has not started.</p>"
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

    return {
        "anilist_id": anime["id"],
        "title": title,
        "titles": titles,
        "status": anime_status(anime),
        "format": anime.get("format"),
        "season": season,
        "episodes": anime.get("episodes"),
        "description": anime.get("description"),
        "studio": studio,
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
        sync_upcoming(anime_list, state, save_state)
    except Exception as error:
        print(
            "[UPCOMING] Sync failed. "
            "Continuing Blogger automation:",
            error,
        )

    Path("output/thumbnails").mkdir(parents=True, exist_ok=True)

    processed = 0
    drafts_created = 0
    draft_candidates_seen = set()

    try:
        for anime in anime_list:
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

            matches = index.get(key, [])
            new_labels = labels_for(status, anime_data.get("format"))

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

                        if (
                            config.AUTO_UPDATE_LIVE_POSTS
                            and (
                                updated_html != html
                                or sorted(old_labels) != sorted(new_labels)
                            )
                        ):
                            update_post(
                                api,
                                post["id"],
                                post.get("title", title),
                                updated_html,
                                new_labels,
                                False,
                            )
                        continue

                    # Do not treat scheduled posts as drafts.
                    if post_status != "DRAFT":
                        continue

                    # Enrich a draft only once after a successful real update.
                    if (
                        config.AUTO_FILL_OLD_DRAFTS
                        and has_missing_info(html)
                        and post_id not in state["enriched_draft_ids"]
                    ):
                        pending_key = "draft:" + post_id
                        article = state["pending_articles"].get(pending_key)

                        if article is None:
                            try:
                                article = generate_with_checkpoint(
                                    state,
                                    anime_data,
                                    html,
                                )
                                state["pending_articles"][pending_key] = article
                                save_state(state)
                            except GeminiTransientError as error:
                                print(
                                    "[GEMINI] Skipping draft enrichment:",
                                    title,
                                    "-", error,
                                )
                                continue

                        update_post(
                            api,
                            post["id"],
                            article["title"],
                            article["content"],
                            article.get("labels", new_labels),
                            True,
                        )

                        # update_post returns None in DRY_RUN mode.
                        # Only mark enriched after a real Blogger update.
                        if not config.DRY_RUN:
                            state["pending_articles"].pop(pending_key, None)
                            if post_id not in state["enriched_draft_ids"]:
                                state["enriched_draft_ids"].append(post_id)
                            save_state(state)

                processed += 1
                continue

            # New anime candidate: create a Blogger Draft, never publish.
            if drafts_created >= config.MAX_DRAFTS_PER_RUN:
                print(
                    "Per-run draft limit reached. "
                    "Remaining anime will be checked next run."
                )
                break

            pending_key = "new:" + anime_id
            article = state["pending_articles"].get(pending_key)

            if article is None:
                try:
                    article = generate_with_checkpoint(state, anime_data)
                    # Save generated content before attempting Blogger insertion.
                    state["pending_articles"][pending_key] = article
                    save_state(state)
                except GeminiTransientError as error:
                    print(
                        "[GEMINI] Skipping new draft:",
                        title,
                        "-", error,
                    )
                    processed += 1
                    continue

            thumb_path = f"output/thumbnails/{anime_id}.jpg"
            make_thumbnail(
                title,
                status,
                anime_data["season"],
                anime_data["studio"],
                thumb_path,
            )

            content = article["content"]

            # Reuse a previously uploaded URL to avoid duplicate Cloudinary
            # assets on later dry runs or retries.
            thumb_url = state["thumbnail_urls"].get(anime_id, "")

            if not thumb_url:
                try:
                    thumb_url = upload_to_cloudinary(thumb_path)
                except Exception as error:
                    # A thumbnail failure must not stop draft generation.
                    print(
                        "[CLOUDINARY] Unexpected upload error; "
                        "continuing without thumbnail:",
                        error,
                    )
                    thumb_url = ""

                if thumb_url:
                    state["thumbnail_urls"][anime_id] = thumb_url
                    save_state(state)

            if thumb_url:
                safe_title = escape(title, quote=True)
                image_html = (
                    '<div class="separator">'
                    f'<img src="{thumb_url}" '
                    f'alt="{safe_title} anime thumbnail" '
                    'width="1200" />'
                    '</div>'
                )
                content = image_html + content
            else:
                print(
                    "[CLOUDINARY] Thumbnail was generated locally but "
                    "could not be uploaded; continuing without thumbnail."
                )

            create_post(
                api,
                article["title"],
                content,
                article.get("labels", new_labels),
            )

            drafts_created += 1
            processed += 1

            # In DRY_RUN mode keep the cached article for a later real run.
            if not config.DRY_RUN:
                state["pending_articles"].pop(pending_key, None)
                save_state(state)

        print(
            f"Processed {processed} anime candidates. "
            f"New draft candidates: {drafts_created}."
        )

    except DailyRequestLimitReached as error:
        print("SAFE STOP:", error)

    except GeminiQuotaError as error:
        print("GEMINI QUOTA STOP:", error)

    finally:
        save_state(state)
        recent = recent_request_timestamps(state)
        print(
            "Gemini requests in rolling 24 hours:",
            len(recent),
            "/",
            config.MAX_GEMINI_REQUESTS_24H,
        )
