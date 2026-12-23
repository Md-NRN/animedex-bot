import json
import google.generativeai as genai
from . import config

SYSTEM = '''You write for AnimeDex World. Create accurate English anime articles in clean Blogger-friendly HTML.
Use these sections when supported: Anime Overview, Introduction, Story Overview, Main Characters,
Voice Actors, Animation & Sound, Trailer / Visual Gallery, Release Date, Where to Watch, Dub Status,
Episode Schedule, Achievements & Popularity, Ratings, Fan Reaction & Commentary Review, Final Thoughts,
FAQs, SEO Details. Separate sections with <hr>. Use emojis tastefully in headings.
Never invent cast, staff, dates, episode counts, ratings, streaming services or fan quotations.
Clearly mark unannounced information as TBA / Not announced. Add machine-readable markers:
<!-- ADW:ANIME_ID=... --> and <!-- ADW:EPISODE_TRACKER --> around the episode table.
Return JSON with keys title, content, labels, search_description, status.
'''
def generate_article(anime, existing_html=""):
    genai.configure(api_key=config.GEMINI_API_KEY)
    model = genai.GenerativeModel("gemini-2.0-flash")
    prompt = SYSTEM + "\nANIME DATA:\n" + json.dumps(anime, ensure_ascii=False) + "\nEXISTING DRAFT HTML (if any):\n" + existing_html[:12000]
    response = model.generate_content(prompt)
    raw = response.text.strip()
    if raw.startswith("```"):
        raw = raw.split("\n",1)[1].rsplit("```",1)[0]
    data = json.loads(raw)
    return data
