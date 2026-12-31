import re
import requests

from . import config


TMDB_API_URL = "https://api.themoviedb.org/3"


def _normalize_title(value):
    return re.sub(r"[^a-z0-9]+", " ", (value or "").casefold()).strip()


def _platform_link(anime, site):
    for link in anime.get("externalLinks") or []:
        if (link.get("site") or "").casefold() == site.casefold():
            return link.get("url") or ""
    return ""


def _tmdb_search(anime, media_type, api_key):
    titles = anime.get("titles") or {}
    title = (
        titles.get("english")
        or titles.get("romaji")
        or titles.get("native")
        or anime.get("title")
        or ""
    )
    year = (anime.get("start_date") or {}).get("year")
    params = {"api_key": api_key, "query": title}
    if year:
        params["first_air_date_year" if media_type == "tv" else "year"] = year

    response = requests.get(
        f"{TMDB_API_URL}/search/{media_type}",
        params=params,
        timeout=20,
    )
    response.raise_for_status()
    results = response.json().get("results") or []

    aliases = {
        _normalize_title(value)
        for value in (
            titles.get("english"),
            titles.get("romaji"),
            titles.get("native"),
            anime.get("title"),
        )
        if value
    }

    for result in results:
        result_titles = (
            result.get("name"),
            result.get("original_name"),
            result.get("title"),
            result.get("original_title"),
        )
        if aliases.intersection(
            _normalize_title(value)
            for value in result_titles
            if value
        ):
            return result
    return None


def fetch_tmdb_review_snapshot(anime):
    if not config.TMDB_API_KEY:
        return {
            "status": "TMDB_API_KEY is not configured",
            "score": None,
            "review_count": None,
            "sample_count": 0,
            "sample_average": None,
            "url": "",
        }

    for media_type in ("tv", "movie"):
        result = _tmdb_search(anime, media_type, config.TMDB_API_KEY)
        if not result:
            continue

        media_id = result.get("id")
        response = requests.get(
            f"{TMDB_API_URL}/{media_type}/{media_id}/reviews",
            params={"api_key": config.TMDB_API_KEY, "page": 1},
            timeout=20,
        )
        response.raise_for_status()
        review_data = response.json()
        reviews = review_data.get("results") or []
        review_count = review_data.get("total_results")
        ratings = [
            float(review["author_details"]["rating"])
            for review in reviews
            if (review.get("author_details") or {}).get("rating") is not None
        ]
        media_name = "tv" if media_type == "tv" else "movie"
        return {
            "status": "available",
            "score": (
                result.get("vote_average")
                if result.get("vote_count")
                else None
            ),
            "review_count": review_count,
            "sample_count": len(ratings),
            "sample_average": (
                round(sum(ratings) / len(ratings), 1)
                if ratings else None
            ),
            "url": f"https://www.themoviedb.org/{media_name}/{media_id}",
        }

    return {
        "status": "No exact-title TMDB match",
        "score": None,
        "review_count": None,
        "sample_count": 0,
        "sample_average": None,
        "url": "",
    }


def platform_review_data(anime):
    anilist = anime.get("anilist_reviews") or {}
    tmdb = fetch_tmdb_review_snapshot(anime)
    crunchyroll_url = _platform_link(anime, "Crunchyroll")

    return {
        "AniList": {
            "status": (
                "available"
                if anilist.get("score") is not None
                else "No score available"
            ),
            **anilist,
        },
        "Crunchyroll": {
            "status": "No public review feed available",
            "score": None,
            "review_count": None,
            "sample_count": 0,
            "sample_average": None,
            "url": crunchyroll_url,
        },
        "TMDB": tmdb,
    }
