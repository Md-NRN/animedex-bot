"""Drafts the text sections of a post with a FREE Google AI Studio (Gemini) API key.

If GEMINI_API_KEY is missing, or the API fails / hits the free limit, this returns None and the
draft simply keeps its yellow "WRITE HERE" boxes, so the bot never breaks because of the writer.

The model only gets facts that AniList returned. It is told not to invent anything.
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
        return [forced]
    r = requests.get(f"{API}/models", headers=_headers(key), params={"pageSize": 200}, timeout=30)
    r.raise_for_status()
    names = []
    for mod in r.json().get("models", []):
        n = mod["name"].replace("models/", "")
        if "generateContent" not in mod.get("supportedGenerationMethods", []):
            continue
        low = n.lower()
        if "flash" not in low or any(x in low for x in ("image", "tts", "live", "audio", "embedding", "thinking", "exp", "preview")):
            continue
        names.append(n)
    names.sort(reverse=True)  # newest-looking names first
    # try plain "flash-lite" variants early: cheapest/most likely to be on the free tier
    names.sort(key=lambda n: 0 if "lite" in n.lower() else 1)
    return names[:6]


def _facts(m, kind, bot):
    t = m["title"]
    edges = (m.get("characters") or {}).get("edges") or []
    staff = bot.staff_map(m)
    return {
        "english_title": t.get("english"), "romaji_title": t.get("romaji"), "japanese_title": t.get("native"),
        "format": m.get("format"), "source_type": m.get("source"), "genres": m.get("genres"),
        "studio": bot.studio_of(m), "staff": staff,
        "season": f"{m.get('season')} {m.get('seasonYear')}" if m.get("season") else None,
        "premiere_date": bot.fmt_date(m.get("startDate")), "final_episode_date": bot.fmt_date(m.get("endDate")),
        "episodes": m.get("episodes"), "episode_minutes": m.get("duration"),
        "streaming_platforms": sorted({l["site"] for l in bot.streaming_links(m)}),
        "characters": [
            {"name": e["node"]["name"]["full"], "role": e["role"],
             "japanese_voice_actor": ", ".join(v["name"]["full"] for v in e.get("voiceActors") or []) or None}
            for e in edges[:6]],
        "reference_synopsis": (m.get("description") or "")[:2500],
    }


PROMPT = """You are the staff writer of AnimeDex World, an English anime news and guide blog.
Write the text sections of one article using ONLY the FACTS below.

STRICT RULES
- Never invent staff, cast, dates, episode counts, songs, awards, sales, rankings, streaming platforms, plot events or character traits that are not in FACTS. If something is unknown, say it has not been announced or confirmed.
- reference_synopsis is background only. Rewrite everything in your own words. Do not copy phrases. No major spoilers: describe the premise and setup, not twists or endings.
- Do not claim you watched it and do not give review scores. No fake fan quotes.
- Do NOT use wording that becomes wrong when the airing status changes (avoid "currently airing", "upcoming", "not yet released", "will premiere").
- Do NOT write specific dates, years, episode counts or schedules in the text: those are shown (and kept up to date) in other parts of the page. Refer to them generally, e.g. "as listed in the release section".
- If the anime has not aired, discuss animation and appeal only through confirmed studio/staff/source facts, as expectations, not judgements of finished work.
- Professional, engaging, natural English. Mention the English title (or romaji if no English title) in the first introduction paragraph.
- Plain text only inside strings (no markdown, no HTML, no emoji).

Return ONLY valid JSON with exactly these keys:
{{
  "introduction": [3 or 4 paragraphs],
  "story": [4 or 5 paragraphs: world and setting, protagonist, central conflict, notable elements and themes, how it connects to earlier seasons/source if facts say so],
  "characters": {{ "<exact character name from FACTS>": "one paragraph (3-4 sentences) using only given facts" }},
  "animation": [2 paragraphs],
  "worth_watching": [ {{"heading": "short title", "text": "2-3 sentences"}} x 4 ],
  "final_thoughts": [2 paragraphs, ending with who the anime is for]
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
        "animation": strs(d.get("animation"), 4),
        "final_thoughts": strs(d.get("final_thoughts"), 3),
        "characters": {str(k): str(v).strip() for k, v in (d.get("characters") or {}).items() if str(v).strip()}
        if isinstance(d.get("characters"), dict) else {},
        "worth_watching": [
            {"heading": str(w.get("heading", "")).strip(), "text": str(w.get("text", "")).strip()}
            for w in (d.get("worth_watching") or []) if isinstance(w, dict) and w.get("heading") and w.get("text")][:6],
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
                    f"{API}/models/{name}:generateContent", headers=_headers(key), timeout=120,
                    json={"contents": [{"parts": [{"text": prompt}]}],
                          "generationConfig": {"temperature": 0.6, "responseMimeType": "application/json"}})
                if r.status_code == 429:
                    time.sleep(20)  # free-tier per-minute limit: wait once, then try the next model
                    continue
                r.raise_for_status()
                text = r.json()["candidates"][0]["content"]["parts"][0]["text"]
                result = _clean(_extract_json(text))
                _models = [name] + [x for x in _models if x != name]  # keep the working one first
                time.sleep(6)  # stay under free-tier requests/minute
                return result
            except Exception as e:
                print(f"writer: {name} failed ({type(e).__name__}: {str(e)[:120]})")
                break
    print("writer: no model worked, leaving WRITE HERE boxes")
    _dead = True
    return None
