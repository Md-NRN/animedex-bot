
import requests
from . import config

QUERY = """
query ($page:Int,$perPage:Int) {
  Page(page:$page, perPage:$perPage) {
    pageInfo {
      hasNextPage
    }
    media(
      type: ANIME,
      sort: UPDATED_AT_DESC,
      status_in: [NOT_YET_RELEASED, RELEASING, FINISHED]
    ) {
      id
      idMal
      title {
        romaji
        english
        native
      }
      coverImage {
        large
        extraLarge
      }
      format
      status
      season
      seasonYear
      episodes
      duration
      source
      isAdult
      description(asHtml:false)
      startDate {
        year
        month
        day
      }
      endDate {
        year
        month
        day
      }
      studios(isMain:true) {
        nodes {
          name
        }
      }
      staff(perPage:5, sort:RELEVANCE) {
        edges {
          role
          node {
            name {
              full
            }
          }
        }
      }
      nextAiringEpisode {
        airingAt
        timeUntilAiring
        episode
      }
      genres
      siteUrl
      trailer {
        id
        site
      }
    }
  }
}
"""

UPCOMING_QUERY = (
    QUERY
    .replace("sort: UPDATED_AT_DESC", "sort: START_DATE")
    .replace(
        "status_in: [NOT_YET_RELEASED, RELEASING, FINISHED]",
        "status: NOT_YET_RELEASED",
    )
)

ONGOING_QUERY = (
    QUERY
    .replace("sort: UPDATED_AT_DESC", "sort: START_DATE_DESC")
    .replace(
        "status_in: [NOT_YET_RELEASED, RELEASING, FINISHED]",
        "status: RELEASING",
    )
)

BY_IDS_QUERY = (
    QUERY
    .replace(
        "query ($page:Int,$perPage:Int)",
        "query ($ids:[Int])",
    )
    .replace(
        "Page(page:$page, perPage:$perPage)",
        "Page(perPage:50)",
    )
    .replace(
        "sort: UPDATED_AT_DESC,\n      status_in: [NOT_YET_RELEASED, RELEASING, FINISHED]",
        "id_in: $ids",
    )
)


def _fetch_pages(query, page, per_page, max_pages, extra_variables=None):
    all_anime = []

    for current_page in range(page, page + max_pages):
        variables = {
            "page": current_page,
            "perPage": per_page,
        }
        variables.update(extra_variables or {})
        response = requests.post(
            config.ANILIST_API_URL,
            json={
                "query": query,
                "variables": variables,
            },
            timeout=45
        )

        response.raise_for_status()
        result = response.json()

        if result.get("errors"):
            raise RuntimeError(
                f"AniList API error: {result['errors']}"
            )

        page_data = result.get("data", {}).get("Page")

        if not page_data:
            raise RuntimeError(
                "AniList returned an invalid response."
            )

        anime_items = page_data.get("media", [])
        all_anime.extend(anime_items)

        page_info = page_data.get("pageInfo", {})

        if not page_info.get("hasNextPage", False):
            break

    return all_anime


def fetch_recent(page=1, per_page=50, max_pages=3):
    anime = _fetch_pages(QUERY, page, per_page, max_pages)
    print(
        f"[ANILIST] Retrieved {len(anime)} recently updated anime "
        f"from up to {max_pages} pages."
    )
    return anime


def fetch_upcoming(page=1, per_page=50, max_pages=3):
    anime = _fetch_pages(
        UPCOMING_QUERY,
        page,
        per_page,
        max_pages,
    )
    print(
        f"[ANILIST] Retrieved {len(anime)} future-release anime "
        f"from up to {max_pages} pages."
    )
    return anime


def fetch_ongoing(page=1, per_page=50, max_pages=3):
    anime = _fetch_pages(ONGOING_QUERY, page, per_page, max_pages)
    print(
        f"[ANILIST] Retrieved {len(anime)} currently airing anime "
        f"from up to {max_pages} pages."
    )
    return anime


def fetch_by_ids(anime_ids):
    anime = []
    ids = [int(anime_id) for anime_id in anime_ids if str(anime_id).isdigit()]

    for offset in range(0, len(ids), 50):
        response = requests.post(
            config.ANILIST_API_URL,
            json={
                "query": BY_IDS_QUERY,
                "variables": {"ids": ids[offset:offset + 50]},
            },
            timeout=45,
        )
        response.raise_for_status()
        result = response.json()

        if result.get("errors"):
            raise RuntimeError(f"AniList API error: {result['errors']}")

        page_data = result.get("data", {}).get("Page")
        if not page_data:
            raise RuntimeError("AniList returned an invalid response.")

        anime.extend(page_data.get("media", []))

    print(f"[ANILIST] Refreshed details for {len(anime)} saved anime.")
    return anime
