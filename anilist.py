import requests
from . import config

QUERY = '''
query ($page:Int,$perPage:Int) {
  Page(page:$page, perPage:$perPage) {
    media(type:ANIME, sort:UPDATED_AT_DESC, status_in:[NOT_YET_RELEASED,RELEASING,FINISHED]) {
      id idMal title { romaji english native } format status season seasonYear episodes
      description(asHtml:false) startDate { year month day } endDate { year month day }
      studios(isMain:true) { nodes { name } }
      nextAiringEpisode { airingAt timeUntilAiring episode }
      genres siteUrl
    }
  }
}'''

def fetch_recent(page=1, per_page=50):
    r = requests.post(config.ANILIST_API_URL, json={"query": QUERY, "variables":{"page":page,"perPage":per_page}}, timeout=45)
    r.raise_for_status()
    return r.json()["data"]["Page"]["media"]
