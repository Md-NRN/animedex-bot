
from datetime import date

from . import config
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

    release_month = ""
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
        or ""
    )

    return {
        "id": "",
        "title": title,
        "japaneseTitle": titles.get("native") or "",
        "alternativeTitle": alternative,
        "poster": (
            (anime.get("coverImage") or {}).get("extraLarge")
            or (anime.get("coverImage") or {}).get("large")
            or ""
        ),
        "banner": "",
        "releaseDate": _date_value(start),
        "releaseMonth": release_month,
        "releaseYear": str(season_year or start.get("year") or ""),
        "releaseSeason": (
            f"{season.title()} {season_year}".strip()
            if season else ""
        ),
        "format": anime.get("format") or "TV",
        "genres": ", ".join(anime.get("genres") or []),
        "studio": studio,
        "source": "",
        "episodes": str(anime.get("episodes") or ""),
        "duration": "",
        "ageRating": "",
        "status": "Upcoming",
        "animeDexUrl": "",
        "officialUrl": "",
        "trailerUrl": "",
        "malUrl": "",
        "anilistUrl": anime.get("siteUrl") or "",
        "displayOrder": 0,
        "featured": False,
        "active": True,
    }


def _anilist_id_from_url(url):
    if not url:
        return ""

    return str(url).rstrip("/").split("/")[-1]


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

    actions_needed = []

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
            actions_needed.append(
                ("add", anilist_id, new_record)
            )
            continue

        # Keep the existing Sheet ID and existing fields.
        updated_record = dict(current_record)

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

            actions_needed.append(
                ("update", anilist_id, updated_record)
            )
        else:
            saved_records[anilist_id] = updated_record

    if not actions_needed:
        save_state(state)
        print(
            "[UPCOMING] No Sheet changes required. "
            "No new not-yet-released anime in these candidates."
        )
        return

    change_limit = config.MAX_UPCOMING_CHANGES_PER_RUN
    deferred_count = max(0, len(actions_needed) - change_limit)
    actions_needed = actions_needed[:change_limit]
    if deferred_count:
        print(
            f"[UPCOMING] Deferring {deferred_count} changes "
            f"to later runs (limit {change_limit})."
        )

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

            saved_records[anilist_id] = saved_record

        elif action == "update":
            result = update_anime(record)
            saved_records[anilist_id] = (
                result.get("data") or record
            )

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
