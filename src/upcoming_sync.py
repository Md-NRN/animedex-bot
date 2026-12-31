
from datetime import date

from . import config
from .anilist import fetch_by_ids
from .panel import (
    authenticate,
    list_active_anime,
    add_anime,
    update_anime,
)


def _date_value(value):
    if not value:
        return ""

    year = value.get("year")
    month = value.get("month")
    day = value.get("day")

    if not year or not month or not day:
        return ""

    try:
        return date(int(year), int(month), int(day)).isoformat()
    except (TypeError, ValueError):
        return ""


def _source_value(source):
    if not source:
        return "TBA"

    return source.replace("_", " ").title()


def _trailer_url(trailer):
    if not trailer:
        return ""

    trailer_id = trailer.get("id")
    site = (trailer.get("site") or "").lower()
    if not trailer_id:
        return ""
    if site == "youtube":
        return f"https://www.youtube.com/watch?v={trailer_id}"
    if site == "dailymotion":
        return f"https://www.dailymotion.com/video/{trailer_id}"
    return ""


def _make_record(anime):
    titles = anime.get("title") or {}
    title = (
        titles.get("english")
        or titles.get("romaji")
        or titles.get("native")
        or "Untitled Anime"
    )

    start = anime.get("startDate") or {}
    studio_nodes = (anime.get("studios") or {}).get("nodes") or []

    studio = (
        studio_nodes[0].get("name", "")
        if studio_nodes else ""
    )

    season = anime.get("season") or ""
    season_year = anime.get("seasonYear") or ""
    release_year = season_year or start.get("year")

    release_month = "TBA"
    if start.get("month"):
        try:
            release_month = date(
                2000, int(start["month"]), 1
            ).strftime("%B")
        except (TypeError, ValueError):
            pass

    alternative = (
        titles.get("romaji")
        or titles.get("native")
        or "TBA"
    )
    anime_format = {
        "TV": "TV Series",
        "TV_SHORT": "TV Short",
        "MOVIE": "Movie",
        "SPECIAL": "Special",
        "OVA": "OVA",
        "ONA": "ONA",
        "MUSIC": "Music",
    }.get(anime.get("format"), "TBA")
    trailer_url = _trailer_url(anime.get("trailer"))
    mal_id = anime.get("idMal")
    duration = anime.get("duration")
    studio = studio or "TBA"
    genres = ", ".join(anime.get("genres") or []) or "TBA"
    episodes = anime.get("episodes")

    return {
        "id": "",
        "title": title,
        "japaneseTitle": titles.get("native") or "TBA",
        "alternativeTitle": alternative,
        "poster": (
            (anime.get("coverImage") or {}).get("extraLarge")
            or (anime.get("coverImage") or {}).get("large")
            or ""
        ),
        "banner": "",
        "releaseDate": _date_value(start) or "TBA",
        "releaseMonth": release_month,
        "releaseYear": str(release_year or "TBA"),
        "releaseSeason": (
            f"{season.title()} {season_year or 'TBA'}"
            if season else "TBA"
        ),
        "format": anime_format,
        "genres": genres,
        "studio": studio,
        "source": _source_value(anime.get("source")),
        "episodes": str(episodes) if episodes else "TBA",
        "duration": f"{duration} min" if duration else "TBA",
        "ageRating": "18+" if anime.get("isAdult") else "TBA",
        "status": "Upcoming",
        "animeDexUrl": "",
        "officialUrl": "",
        "trailerUrl": trailer_url,
        "malUrl": f"https://myanimelist.net/anime/{mal_id}" if mal_id else "",
        "anilistUrl": anime.get("siteUrl") or "",
        "displayOrder": 0,
        "featured": False,
        "active": True,
    }


def _anilist_id_from_url(url):
    if not url:
        return ""

    return str(url).rstrip("/").split("/")[-1]


ANILIST_FIELDS = (
    "title",
    "japaneseTitle",
    "alternativeTitle",
    "poster",
    "releaseDate",
    "releaseMonth",
    "releaseYear",
    "releaseSeason",
    "format",
    "genres",
    "studio",
    "source",
    "episodes",
    "duration",
    "ageRating",
    "animeDexUrl",
    "officialUrl",
    "trailerUrl",
    "malUrl",
    "anilistUrl",
)

TBA_FIELDS = {
    "japaneseTitle",
    "alternativeTitle",
    "releaseDate",
    "releaseMonth",
    "releaseYear",
    "releaseSeason",
    "format",
    "genres",
    "studio",
    "source",
    "episodes",
    "duration",
    "ageRating",
}


def _merge_anilist_fields(current_record, anime):
    enriched = _make_record(anime)
    updated = dict(current_record)

    for field in ANILIST_FIELDS:
        new_value = enriched.get(field, "")
        current_value = updated.get(field, "")
        if new_value and new_value != "TBA":
            updated[field] = new_value
        elif not str(current_value or "").strip():
            updated[field] = "TBA" if field in TBA_FIELDS else new_value

    return updated


def sync_upcoming(anime_list, state, save_state):
    if not config.PANEL_API_URL:
        print("[UPCOMING] API URL not configured. Sync skipped.")
        return

    state.setdefault("upcoming_sheet_records", {})
    saved_records = state["upcoming_sheet_records"]

    if not isinstance(saved_records, dict):
        saved_records = {}
        state["upcoming_sheet_records"] = saved_records

    # Public list contains active Sheet records only.
    active_records = list_active_anime()

    records_by_anilist_id = {}

    for record in active_records:
        anilist_id = _anilist_id_from_url(
            record.get("anilistUrl")
        )

        if anilist_id:
            records_by_anilist_id[anilist_id] = record

    candidate_ids = {
        str(anime.get("id"))
        for anime in anime_list
        if anime.get("id")
    }
    saved_ids = {
        str(anime_id)
        for anime_id in saved_records
        if str(anime_id).isdigit()
    }
    active_ids = set(records_by_anilist_id)
    missing_ids = (saved_ids | active_ids) - candidate_ids
    if missing_ids:
        try:
            anime_list = list(anime_list) + fetch_by_ids(sorted(missing_ids))
        except Exception as error:
            print(
                "[UPCOMING] Saved-record detail refresh failed; "
                "continuing with current candidates:",
                error,
            )

    anime_status_counts = {}
    for anime in anime_list:
        status = anime.get("status") or "UNKNOWN"
        anime_status_counts[status] = anime_status_counts.get(status, 0) + 1
    print(
        "[UPCOMING] Sync candidates by AniList status:",
        anime_status_counts,
        "| active panel records:",
        len(active_records),
    )

    existing_updates = []
    new_additions = []

    for anime in anime_list:
        anilist_id = str(anime.get("id") or "")
        if not anilist_id:
            continue

        ani_status = anime.get("status") or ""
        record = records_by_anilist_id.get(anilist_id)

        saved = saved_records.get(anilist_id)

        if record:
            current_record = dict(record)
        elif isinstance(saved, dict):
            current_record = dict(saved)
        else:
            current_record = None

        if current_record is None:
            if ani_status != "NOT_YET_RELEASED":
                continue

            new_record = _make_record(anime)
            new_additions.append(
                ("add", anilist_id, new_record)
            )
            continue

        updated_record = _merge_anilist_fields(current_record, anime)

        if ani_status == "RELEASING":
            target_status = "Ongoing"
            target_active = False
        elif ani_status == "FINISHED":
            target_status = "Completed"
            target_active = False
        else:
            # Do not overwrite Confirmed/Announced/Upcoming
            # while AniList still says NOT_YET_RELEASED.
            target_status = current_record.get("status", "Upcoming")
            target_active = current_record.get("active", True)

        if (
            updated_record.get("status") != target_status
            or updated_record.get("active") != target_active
        ):
            updated_record["status"] = target_status
            updated_record["active"] = target_active

        if updated_record != current_record:
            existing_updates.append(
                ("update", anilist_id, updated_record)
            )
        elif current_record:
            saved_records[anilist_id] = updated_record

    update_limit = config.MAX_UPCOMING_UPDATES_PER_RUN
    deferred_updates = max(0, len(existing_updates) - update_limit)
    if deferred_updates:
        print(
            f"[UPCOMING] Deferring {deferred_updates} record updates "
            f"to later runs (limit {update_limit})."
        )
    existing_updates = existing_updates[:update_limit]

    change_limit = config.MAX_UPCOMING_CHANGES_PER_RUN
    deferred_additions = max(0, len(new_additions) - change_limit)
    if deferred_additions:
        print(
            f"[UPCOMING] Deferring {deferred_additions} new records "
            f"to later runs (limit {change_limit})."
        )
    new_additions = new_additions[:change_limit]

    # Existing rows are refreshed independently of the new-record limit.
    actions_needed = existing_updates + new_additions
    if not actions_needed:
        save_state(state)
        print(
            "[UPCOMING] No Sheet changes required. "
            "No new not-yet-released anime in these candidates."
        )
        return

    if config.DRY_RUN:
        for action, anilist_id, record in actions_needed:
            print(
                f"[DRY RUN] Upcoming Sheet {action}: "
                f"{record.get('title')} "
                f"(AniList ID: {anilist_id})"
            )
        print(
            f"[UPCOMING] {len(actions_needed)} changes "
            "identified. No Sheet data was changed."
        )
        save_state(state)
        return

    # Authenticate only when an actual write is required.
    authenticate()

    for action, anilist_id, record in actions_needed:
        if action == "add":
            result = add_anime(record)
            saved_record = result.get("data") or {}

            if not saved_record.get("id"):
                raise RuntimeError(
                    f"Sheet did not return an ID for {record['title']}."
                )

            saved_records[anilist_id] = {**record, **saved_record}

        elif action == "update":
            result = update_anime(record)
            saved_records[anilist_id] = {
                **record,
                **(result.get("data") or {}),
            }

        save_state(state)

        print(
            f"[UPCOMING] {action.upper()} successful: "
            f"{record.get('title')} "
            f"(AniList ID: {anilist_id})"
        )

    print(
        f"[UPCOMING] Sync completed: "
        f"{len(actions_needed)} changes."
    )
