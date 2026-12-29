
import json
import re
import time

from google import genai
from google.genai import types

from . import config


class GeminiQuotaError(RuntimeError):
    pass


class GeminiTransientError(RuntimeError):
    pass


SYSTEM = """
You write for AnimeDex World.

Create accurate, detailed English anime articles in clean
Blogger-friendly HTML.

Use these sections in this exact order:
Anime Overview, Introduction, Story Overview, Main Characters,
Voice Actors and Cast, Animation and Visual Style, Episode Release
Schedule, Screenshot / Visual Gallery, Dub Status, Streaming,
Upcoming Episodes and Future Projects, Ratings and Review,
Fan Reaction and Commentary Review, Final Thoughts, FAQs.
Add relevant anime-specific sections between Animation and Visual Style
and Episode Release Schedule only when they genuinely apply.

Anime Overview fields:
Japanese Title, English Title, Author, Studio, Original Run,
Episodes, Genres.

Do not use <hr>. Put a Blogger jump marker exactly as
<p><!--more--></p> immediately before every main section heading
except Anime Overview. Keep the episode tracker before Screenshot /
Visual Gallery.
Use emojis tastefully in headings.
Use proper HTML headings, paragraphs, lists and tables.

Never invent cast, staff, dates, episode counts, ratings,
streaming services or fan quotations.

Clearly mark unannounced information as TBA / Not announced.
Do not present speculation as confirmed news.

Include this exact anime ID marker:
<!-- ADW:ANIME_ID=ANILIST_ID_HERE -->

For the episode tracker, use these exact markers:
<!-- ADW:EPISODE_TRACKER_START -->
<!-- ADW:EPISODE_TRACKER_END -->

Put the episode schedule/status content between those markers.
Inside the markers, use an HTML table with Episode, Release Date (UTC),
and Status columns. Use a row for the next known episode and clearly
mark unavailable dates as TBA.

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

    if raw.startswith("```"):
        raw = re.sub(r"^```(?:json)?\s*", "", raw)
        raw = re.sub(r"\s*```$", "", raw)

    start = raw.find("{")
    end = raw.rfind("}")

    if start == -1 or end == -1 or end <= start:
        raise ValueError("Gemini did not return a valid JSON object.")

    return raw[start:end + 1]


def is_quota_error(error):
    message = str(error).lower()

    return (
        "429" in message
        or "resource_exhausted" in message
        or "quota exceeded" in message
        or "generate content requests per day limit" in message
    )


def is_temporary_error(error):
    if isinstance(error, (TimeoutError, ConnectionError)):
        return True

    message = str(error).lower()
    return any(
        code in message
        for code in (
            "503",
            "504",
            "408",
            "524",
            "unavailable",
            "deadline_exceeded",
            "deadline exceeded",
            "timed out",
            "timeout",
            "500",
            "502",
        )
    )


def generate_article(anime, existing_html="", before_request=None):

    if not config.GEMINI_API_KEY:
        raise ValueError("GEMINI_API_KEY is missing.")

    client = genai.Client(
        api_key=config.GEMINI_API_KEY,
        http_options=types.HttpOptions(
            timeout=180000,
            retry_options=types.HttpRetryOptions(
                attempts=1
            )
        )
    )

    anime_id = anime.get("anilist_id", "UNKNOWN")

    system_prompt = SYSTEM.replace(
        "ANILIST_ID_HERE",
        str(anime_id)
    )

    prompt = (
        system_prompt
        + "\n\nANIME DATA:\n"
        + json.dumps(anime, ensure_ascii=False, default=str)
        + "\n\nEXISTING DRAFT HTML (if any):\n"
        + existing_html[:12000]
        + "\n\nReturn only the requested JSON object."
    )

    # Retry temporary Gemini server errors up to 3 attempts.
    response = None

    for attempt in range(3):
        try:
            # Reserve/count each actual API attempt, not just a generation
            # batch that may require retries.
            if before_request:
                before_request()

            response = client.models.generate_content(
                model=config.GEMINI_MODEL,
                contents=prompt,
                config=types.GenerateContentConfig(
                    temperature=0.7,
                    max_output_tokens=4096,
                    response_mime_type="application/json"
                )
            )

            break

        except Exception as error:

            if is_quota_error(error):
                raise GeminiQuotaError(
                    "Gemini Free Tier quota is exhausted."
                ) from error

            if not is_temporary_error(error):
                raise

            if attempt == 2:
                raise GeminiTransientError(
                    "Gemini is temporarily unavailable after 3 attempts."
                ) from error

            wait_seconds = 10 * (2 ** attempt)

            print(
                f"[GEMINI] Temporary server error. "
                f"Retrying in {wait_seconds} seconds..."
            )

            time.sleep(wait_seconds)

    if response is None:
        raise GeminiTransientError(
            "Gemini did not return an article after temporary server errors."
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
