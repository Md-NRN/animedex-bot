
import json
import re
import time

from google import genai
from google.genai import types

from . import config


SYSTEM = """
You write for AnimeDex World.

Create accurate, detailed English anime articles in clean Blogger-friendly HTML.

Use these sections when supported:
Anime Overview, Introduction, Story Overview, Main Characters,
Voice Actors, Animation & Sound, Trailer / Visual Gallery,
Release Date, Where to Watch, Dub Status, Episode Schedule,
Achievements & Popularity, Ratings, Fan Reaction & Commentary Review,
Final Thoughts, FAQs, SEO Details.

Anime Overview should include:
Japanese Title, English Title, Author, Studio, Original Run,
Episodes, Genres.

Separate sections with <hr>.
Use emojis tastefully in headings.
Use proper HTML headings, paragraphs, lists and tables.

Never invent cast, staff, dates, episode counts, ratings,
streaming services or fan quotations.

Clearly mark unannounced information as TBA / Not announced.
Do not present speculation as confirmed news.

Add machine-readable markers:
<!-- ADW:ANIME_ID=... -->
<!-- ADW:EPISODE_TRACKER -->

Keep the episode tracker marker around the episode table.

Return valid JSON only with these keys:
title, content, labels, search_description, status.

The content value must contain Blogger-friendly HTML.
The labels value must be a JSON array of strings.
The search_description must be under 150 characters.
The status value should be a suitable anime status.
"""


def clean_json_response(raw):
    if not raw:
        raise ValueError("Gemini returned an empty response.")

    raw = raw.strip()

    # Remove Markdown code fences if present.
    if raw.startswith("```"):
        raw = re.sub(r"^```(?:json)?\s*", "", raw)
        raw = re.sub(r"\s*```$", "", raw)

    # Extract JSON object if additional text is present.
    start = raw.find("{")
    end = raw.rfind("}")

    if start == -1 or end == -1 or end <= start:
        raise ValueError("Gemini did not return a valid JSON object.")

    return raw[start:end + 1]


def generate_article(anime, existing_html=""):

    if not config.GEMINI_API_KEY:
        raise ValueError("GEMINI_API_KEY is missing.")

    client = genai.Client(
        api_key=config.GEMINI_API_KEY,
        http_options=types.HttpOptions(
            timeout=180000,
            retry_options=types.HttpRetryOptions(
                attempts=4,
                initial_delay=2.0,
                max_delay=30.0,
                http_status_codes=[
                    408,
                    429,
                    500,
                    502,
                    503,
                    504
                ]
            )
        )
    )

    prompt = (
        SYSTEM
        + "\n\nANIME DATA:\n"
        + json.dumps(anime, ensure_ascii=False, default=str)
        + "\n\nEXISTING DRAFT HTML (if any):\n"
        + existing_html[:12000]
        + "\n\nReturn only the requested JSON object."
    )

    last_error = None

    for attempt in range(1, 4):

        try:
            response = client.models.generate_content(
                model="gemini-3.8-flash",
                contents=prompt,
                config=types.GenerateContentConfig(
                    temperature=0.7,
                    max_output_tokens=8192,
                    response_mime_type="application/json"
                )
            )

            raw = response.text

            if not raw:
                raise ValueError("Gemini returned no text.")

            data = json.loads(clean_json_response(raw))

            required_keys = [
                "title",
                "content",
                "labels",
                "search_description",
                "status"
            ]

            for key in required_keys:
                if key not in data:
                    raise ValueError(
                        f"Gemini response is missing required key: {key}"
                    )

            if not isinstance(data["labels"], list):
                raise ValueError("Gemini labels must be a JSON array.")

            if not isinstance(data["content"], str):
                raise ValueError("Gemini content must be HTML text.")

            data["search_description"] = str(
                data["search_description"]
            )[:150]

            return data

        except Exception as error:
            last_error = error

            print(
                f"Gemini attempt {attempt}/3 failed: {error}"
            )

            if attempt < 3:
                time.sleep(attempt * 5)

    raise RuntimeError(
        f"Gemini article generation failed after 3 attempts: {last_error}"
    )
