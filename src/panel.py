
import requests
from urllib.parse import urlparse, parse_qsl, urlencode, urlunparse

from . import config


HEADERS = [
    "id",
    "title",
    "japaneseTitle",
    "alternativeTitle",
    "poster",
    "banner",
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
    "status",
    "animeDexUrl",
    "officialUrl",
    "trailerUrl",
    "malUrl",
    "anilistUrl",
    "displayOrder",
    "featured",
    "active",
    "createdAt",
    "updatedAt",
]


def _api_url(action):
    parts = urlparse(config.PANEL_API_URL)
    query = dict(parse_qsl(parts.query))
    query["action"] = action
    return urlunparse(
        parts._replace(query=urlencode(query))
    )


def panel_request(action, **params):
    if not config.PANEL_API_URL:
        print("[INFO] Upcoming panel API URL is not configured.")
        return None

    payload = {
        "action": action,
        "adminKey": config.PANEL_ADMIN_KEY,
        **params,
    }

    response = requests.post(
        config.PANEL_API_URL,
        json=payload,
        timeout=30,
    )
    response.raise_for_status()

    result = response.json()

    if not result.get("success", False):
        raise RuntimeError(
            f"Upcoming API {action} failed: "
            f"{result.get('message', 'Unknown API error')}"
        )

    return result


def authenticate():
    if not config.PANEL_ADMIN_KEY:
        raise RuntimeError("PANEL_ADMIN_KEY is missing.")

    return panel_request("auth")


def list_active_anime():
    if not config.PANEL_API_URL:
        return []

    response = requests.get(
        _api_url("list"),
        timeout=30,
    )
    response.raise_for_status()

    result = response.json()

    if not result.get("success", False):
        raise RuntimeError(
            result.get("message", "Could not read Upcoming Anime list.")
        )

    data = result.get("data", [])

    if not isinstance(data, list):
        raise RuntimeError("Upcoming API returned an invalid list.")

    return data


def add_anime(record):
    payload = {
        key: record.get(key, "")
        for key in HEADERS
        if key not in ("id", "createdAt", "updatedAt")
    }

    return panel_request("add", **payload)


def update_anime(record):
    anime_id = str(record.get("id", "")).strip()

    if not anime_id:
        raise ValueError("Sheet record ID is required for update.")

    payload = {
        key: record.get(key, "")
        for key in HEADERS
        if key not in ("createdAt", "updatedAt")
    }

    payload["id"] = anime_id

    return panel_request("update", **payload)
