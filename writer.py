"""Drafts the text sections of a post with a FREE Google AI Studio (Gemini) API key.

If GEMINI_API_KEY is missing, or the API fails / hits the free limit, this returns None and the
draft simply keeps its yellow "WRITE HERE" boxes, so the bot never breaks because of the writer.

The model only gets facts that AniList (and optional Jikan) returned. It is told not to invent anything.
"""
import json
import os
import re
import time

import requests

API = "https://generativelanguage.googleapis.com/v1beta"
_models = None   # cache of models that worked / are worth trying
_dead = False    # set after repeated failures so we stop wasting calls in one run


def _headers(key):
    return {"x-goog-api-key": key, "Content-Type": "application/json"}


def candidate_models(key):
    """Model names change often, so by default we ask the API which Flash models exist."""
    forced = os.getenv("GEMINI_MODEL")
    if forced:
        return [forced.replace("models/", "").strip()]
    r = requests.get(f"{API}/models", headers=_headers(key), params={"pageSize": 200}, timeout=30)
    r.raise_for_status()
    names = []
    for mod in r.json().get("models", []):
        n = mod["name"].replace("models/", "")
        if "generateContent" not in mod.get("supportedGenerationMethods", []):
            continue
        low = n.lower()
        if "flash" not in low or any(
            x in low for x in ("image", "tts", "live", "audio", "embedding", "thinking", "exp", "preview", "omni")
        ):
            continue
        names.append(n)
    # Prefer standard flash models first, then lite variants, newest-looking first.
    names.sort(key=lambda n: (1 if "lite" in n.lower() else 0, n), reverse=False)
    standard = [n for n in names if "lite" not in n.lower()]
    lite = [n for n in names if "lite" in n.lower()]
    ordered = list(reversed(standard)) + list(reversed(lite))
    preferred = [m for m in ("gemini-2.5-flash", "gemini-2.0-flash", "gemini-1.5-flash") if m in ordered]
    merged = preferred + [n for n in ordered if n not in preferred]
    return merged[:6]


def _jikan_lite(mal_id):
    if not mal_id:
        return {}
    try:
        r = requests.get(f"https://api.jikan.moe/v4/anime/{mal_id}", timeout=20)
        time.sleep(0.8)
        if r.status_code != 200:
            return {}
        d = r.json().get("data") or {}
        return {
            "mal_score": d.get("score"),
            "mal_rank": d.get("rank"),
            "mal_popularity": d.get("popularity"),
            "rating": d.get("rating"),
            "synopsis_mal": (d.get("synopsis") or "")[:1200],
        }
    except Exception:
        return {}


def _facts(m, kind, bot):
    t = m["title"]
    edges = (m.get("characters") or {}).get("edges") or []
    staff = bot.staff_map(m)
    jk = _jikan_lite(m.get("idMal"))
    return {
        "kind": kind,
        "english_title": t.get("english"),
        "romaji_title": t.get("romaji"),
        "japanese_title": t.get("native"),
        "format": m.get("format"),
        "source_type": m.get("source"),
        "genres": m.get("genres"),
        "studio": bot.studio_of(m),
        "staff": staff,
        "season": f"{m.get('season')} {m.get('seasonYear')}" if m.get("season") else None,
        "premiere_date": bot.fmt_date(m.get("startDate")),
        "final_episode_date": bot.fmt_date(m.get("endDate")),
        "episodes": m.get("episodes"),
        "episode_minutes": m.get("duration"),
        "streaming_platforms": sorted({l["site"] for l in bot.streaming_links(m)}),
        "characters": [
            {
                "name": e["node"]["name"]["full"],
                "role": e["role"],
                "japanese_voice_actor": ", ".join(v["name"]["full"] for v in e.get("voiceActors") or []) or None,
            }
            for e in edges[:6]
        ],
        "reference_synopsis": (m.get("description") or "")[:2200],
        "jikan": jk,
    }


PROMPT = """You are the staff writer of AnimeDex World, an English anime news and guide blog.
Write EVERY text section of one article using ONLY the FACTS below.

STRICT RULES
- Never invent staff, cast, dates, episode counts, OP/ED songs, awards, sales, rankings, streaming platforms, plot events, or fake fan quotes.
- If a detail is NOT in FACTS (e.g., OP/ED songs, English dub status, awards, community reaction), explicitly state "Not officially announced yet." or describe only what is confirmed in FACTS.
- Rewrite reference_synopsis / synopsis_mal in original words; no major spoilers.
- Do NOT use status words that go stale ("currently airing", "upcoming", "not yet released", "will premiere").
- Do NOT hardcode specific dates, years, or episode counts in prose; refer to the release section if needed.
- Plain text only inside strings (no markdown, no HTML, no emoji).

Return ONLY valid JSON with these exact keys:
{{
  "introduction": [3 or 4 paragraphs mentioning English/main title in paragraph 1],
  "story": [4 or 5 paragraphs],
  "characters": {{ "<exact character name from FACTS>": "3-4 sentences" }},
  "cast_notes": [1 or 2 paragraphs on cast/VA notes],
  "animation": [2 or 3 paragraphs],
  "music_notes": [1 or 2 paragraphs; state OP/ED not officially announced if absent],
  "gallery_notes": [1 paragraph on visual/poster/promo gallery notes],
  "dub_sub_notes": [1 or 2 paragraphs on Japanese audio and sub/dub confirmation status],
  "watch_notes": [1 paragraph on streaming availability notes],
  "worth_watching": [ {{"heading": "short title", "text": "2-3 sentences"}} ],
  "achievements_notes": [1 or 2 paragraphs using only jikan score/rank/popularity if present, else unconfirmed],
  "fan_review_notes": [2 or 3 paragraphs: editorial take + note that live fan reactions should be verified],
  "faq_extras": [ {{"q": "question", "a": "answer"}} ],
  "final_thoughts": [2 paragraphs]
}}

FACTS:
{facts}
"""


def _extract_json(text):
    text = text.strip()
    text = re.sub(r"^```(?:json)?|```$", "", text, flags=re.M).strip()
    return json.loads(text)


def _clean(d):
    def strs(v, n):
        return [str(x).strip() for x in v if str(x).strip()][:n] if isinstance(v, list) else []

    out = {
        "introduction": strs(d.get("introduction"), 5),
        "story": strs(d.get("story"), 7),
        "cast_notes": strs(d.get("cast_notes"), 3),
        "animation": strs(d.get("animation"), 4),
        "music_notes": strs(d.get("music_notes"), 3),
        "gallery_notes": strs(d.get("gallery_notes"), 2),
        "dub_sub_notes": strs(d.get("dub_sub_notes"), 3),
        "watch_notes": strs(d.get("watch_notes"), 2),
        "achievements_notes": strs(d.get("achievements_notes"), 3),
        "fan_review_notes": strs(d.get("fan_review_notes"), 4),
        "final_thoughts": strs(d.get("final_thoughts"), 3),
        "characters": {
            str(k): str(v).strip()
            for k, v in (d.get("characters") or {}).items()
            if str(v).strip()
        } if isinstance(d.get("characters"), dict) else {},
        "worth_watching": [
            {"heading": str(w.get("heading", "")).strip(), "text": str(w.get("text", "")).strip()}
            for w in (d.get("worth_watching") or [])
            if isinstance(w, dict) and w.get("heading") and w.get("text")
        ][:6],
        "faq_extras": [
            {"q": str(x.get("q", "")).strip(), "a": str(x.get("a", "")).strip()}
            for x in (d.get("faq_extras") or [])
            if isinstance(x, dict) and x.get("q") and x.get("a")
        ][:5],
    }
    if not out["introduction"] or not out["story"]:
        raise ValueError("model answer missing core sections")
    return out


def write_sections(m, kind, bot):
    global _models, _dead
    key = os.getenv("GEMINI_API_KEY")
    if not key or _dead:
        return None
    prompt = PROMPT.format(facts=json.dumps(_facts(m, kind, bot), ensure_ascii=False, indent=1))
    try:
        if _models is None:
            _models = candidate_models(key)
            print("writer: models to try:", _models)
    except Exception as e:
        print("writer: could not list models:", e)
        _dead = True
        return None

    for name in list(_models):
        for attempt in range(2):
            try:
                r = requests.post(
                    f"{API}/models/{name}:generateContent",
                    headers=_headers(key),
                    timeout=120,
                    json={
                        "contents": [{"parts": [{"text": prompt}]}],
                        "generationConfig": {"temperature": 0.5, "responseMimeType": "application/json"},
                    },
                )
                if r.status_code in (429, 503):
                    time.sleep(15 if r.status_code == 429 else 5)
                    continue
                r.raise_for_status()
                text = r.json()["candidates"][0]["content"]["parts"][0]["text"]
                result = _clean(_extract_json(text))
                _models = [name] + [x for x in _models if x != name]
                time.sleep(6)
                return result
            except Exception as e:
                print(f"writer: {name} failed ({type(e).__name__}: {str(e)[:120]})")
                break
    print("writer: no model worked, leaving WRITE HERE boxes")
    _dead = True
    return None
