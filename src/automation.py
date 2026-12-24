
import json
import re
import time
from pathlib import Path

from . import config
from .blogger import (
    service,
    list_all_posts,
    update_post,
    create_post
)
from .anilist import fetch_recent
from .writer import generate_article, GeminiQuotaError
from .thumbnail import make_thumbnail


class DailyRequestLimitReached(RuntimeError):
    pass


def norm(s):
    return re.sub(
        r"[^a-z0-9]+",
        " ",
        (s or "").lower()
    ).strip()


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
        "enriched_draft_ids": []
    }

    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except Exception as error:
        raise RuntimeError(
            f"Cannot read checkpoint file {path}: {error}. "
            "Do not delete it; it contains quota history."
        )

    data.setdefault("request_timestamps", [])
    data.setdefault("pending_articles", {})
    data.setdefault("enriched_draft_ids", [])

    return data


def save_state(state):
    path = Path(config.STATE_FILE)
    path.parent.mkdir(parents=True, exist_ok=True)

    temporary = path.with_suffix(".tmp")

    temporary.write_text(
        json.dumps(state, ensure_ascii=False, indent=2),
        encoding="utf-8"
    )

    temporary.replace(path)


def recent_request_timestamps(state):
    now = time.time()
    cutoff = now - (24 * 60 * 60)

    timestamps = [
        float(value)
        for value in state.get("request_timestamps", [])
        if float(value) > cutoff
    ]

    state["request_timestamps"] = timestamps
    return timestamps


def reserve_gemini_request(state):
    timestamps = recent_request_timestamps(state)

    if len(timestamps) >= config.MAX_GEMINI_REQUESTS_24H:
        raise DailyRequestLimitReached(
            "The configured rolling 24-hour Gemini request limit "
            "has been reached."
        )

    # Reserve before sending the request. This prevents the bot
    # from forgetting a request if the API call times out.
    timestamps.append(time.time())
    state["request_timestamps"] = timestamps
    save_state(state)

    print(
        "Gemini requests reserved in rolling 24h window:",
        len(timestamps),
        "/",
        config.MAX_GEMINI_REQUESTS_24H
    )


def has_missing_info(html):
    html = (html or "").lower()

    markers = [
        "tba",
        "to be announced",
        "not announced"
    ]

    return len(html) < 1800 or any(
        marker in html for marker in markers
    )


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

    pattern = (
        re.escape(start)
        + r".*?"
        + re.escape(end)
    )

    replacement = start + body + end

    return re.sub(
        pattern,
        lambda _: replacement,
        html,
        count=1,
        flags=re.S
    )


def build_anime_data(anime):
    titles = anime.get("title") or {}

    title = (
        titles.get("english")
        or titles.get("romaji")
        or titles.get("native")
        or "Untitled Anime"
    )

    studio_nodes = (
        (anime.get("studios") or {}).get("nodes") or []
    )

    studio = (
        studio_nodes[0].get("name", "TBA")
        if studio_nodes else "TBA"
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
        "season": season,
        "episodes": anime.get("episodes"),
        "description": anime.get("description"),
        "studio": studio,
        "genres": anime.get("genres") or [],
        "site_url": anime.get("siteUrl"),
        "next_episode": anime.get("nextAiringEpisode"),
        "start_date": anime.get("startDate"),
        "end_date": anime.get("endDate")
    }


def generate_with_checkpoint(state, anime, existing_html=""):
    return generate_article(
        anime,
        existing_html,
        before_request=lambda: reserve_gemini_request(state)
    )


def run():
    config.validate()

    state = load_state()

    api = service()
    posts = []

for post_status in ("LIVE", "DRAFT", "SCHEDULED"):
    posts.extend(
        list_all_posts(api, status=post_status)
    )

    index = {}

    for post in posts:
        key = norm(post.get("title", ""))

        if key:
            index.setdefault(key, []).append(post)

    anime_list = fetch_recent()

    Path("output/thumbnails").mkdir(
        parents=True,
        exist_ok=True
    )

    processed = 0
    drafts_created = 0

    try:
        for anime in anime_list:

            anime_data = build_anime_data(anime)

            anime_id = str(anime_data["anilist_id"])
            title = anime_data["title"]
            status = anime_data["status"]

            key = norm(title)
            matches = index.get(key, [])

            new_labels = labels_for(
                status,
                anime.get("format")
            )

            # Existing Blogger post.
            if matches:

                for post in matches:

                    html = post.get("content", "")
                    updated = update_episode_block(
                        html,
                        anime_data
                    )

                    post_status = post.get("status", "")
                    post_id = str(post["id"])

                    if post_status == "LIVE":

                        if (
                            config.AUTO_UPDATE_LIVE_POSTS
                            and (
                                updated != html
                                or sorted(post.get("labels", []))
                                != sorted(new_labels)
                            )
                        ):
                            update_post(
                                api,
                                post["id"],
                                post["title"],
                                updated,
                                new_labels,
                                False
                            )

                        continue

                    # Existing draft enrichment.
                    if (
                        config.AUTO_FILL_OLD_DRAFTS
                        and has_missing_info(html)
                    ):

                        pending_key = "draft:" + post_id

                        article = state[
                            "pending_articles"
                        ].get(pending_key)

                        if article is None:
                            article = generate_with_checkpoint(
                                state,
                                anime_data,
                                html
                            )

                            state["pending_articles"][
                                pending_key
                            ] = article

                            save_state(state)

                        update_post(
                            api,
                            post["id"],
                            article["title"],
                            article["content"],
                            article.get("labels", new_labels),
                            True
                        )

                        if not config.DRY_RUN:
                            state["pending_articles"].pop(
                                pending_key,
                                None
                            )
                            save_state(state)

                processed += 1
                continue

            # New anime candidate.
            pending_key = "new:" + anime_id

            article = state["pending_articles"].get(
                pending_key
            )

            if article is None:

                if drafts_created >= config.MAX_DRAFTS_PER_RUN:
                    print(
                        "Per-run draft limit reached. "
                        "Remaining anime will be checked next run."
                    )
                    break

                article = generate_with_checkpoint(
                    state,
                    anime_data
                )

                # Save generated article before Blogger operation.
                state["pending_articles"][pending_key] = article
                save_state(state)

            thumb_path = (
                f"output/thumbnails/{anime_id}.jpg"
            )

            make_thumbnail(
                title,
                status,
                anime_data["season"],
                anime_data["studio"],
                thumb_path
            )

            thumb_url = (
                f"{config.THUMBNAIL_PUBLIC_BASE_URL}/"
                f"{anime_id}.jpg"
                if config.THUMBNAIL_PUBLIC_BASE_URL
                else ""
            )

            content = article["content"]

            if thumb_url:
                image_html = (
                    '<div class="separator">'
                    f'<img src="{thumb_url}" '
                    f'alt="{title} anime thumbnail" '
                    'width="1200" />'
                    '</div>'
                )

                content = image_html + content

            create_post(
                api,
                article["title"],
                content,
                article.get("labels", new_labels)
            )

            drafts_created += 1
            processed += 1

            # In DRY_RUN, keep the generated article for the
            # next real run instead of losing it.
            if not config.DRY_RUN:
                state["pending_articles"].pop(
                    pending_key,
                    None
                )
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
            config.MAX_GEMINI_REQUESTS_24H
        )
