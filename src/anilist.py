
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
    }
  }
}
"""


def fetch_recent(page=1, per_page=50, max_pages=3):
    all_anime = []

    for current_page in range(page, page + max_pages):
        response = requests.post(
            config.ANILIST_API_URL,
            json={
                "query": QUERY,
                "variables": {
                    "page": current_page,
                    "perPage": per_page
                }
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

    print(
        f"[ANILIST] Retrieved {len(all_anime)} anime "
        f"from up to {max_pages} pages."
    )

    return all_anime
