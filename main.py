#!/usr/bin/env python3
"""AnimeDex World bot.

AniList -> Blogger drafts (post skeleton + branded thumbnail) and automatic
episode-table / status updates for posts this bot already created.

Run locally for a safe preview:  DRY_RUN=1 python main.py
"""
import html
import io
import json
import os
import re
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

import requests
from PIL import Image, ImageDraw, ImageFilter, ImageFont

# --------------------------------------------------------------------------
# Settings (edit these any time)
# --------------------------------------------------------------------------
MAX_NEW_PER_RUN = int(os.getenv("MAX_NEW_PER_RUN", "5"))  # new drafts per run
MIN_POPULARITY = {"airing": 3000, "upcoming": 5000, "announced": 8000}
BRAND = "AnimeDex World"
BRAND_LINE = (
    "Stay connected with AnimeDex World for more anime reviews, seasonal updates, "
    "character guides, release information, and the latest anime news!"
)
DRY_RUN = os.getenv("DRY_RUN") == "1"
ADOPT_MANUAL_POSTS = os.getenv("ADOPT_MANUAL_POSTS", "1") == "1"   # auto-update posts you wrote by hand
FINISHED_LABEL = os.getenv("FINISHED_LABEL", "Completed")          # label when an anime finishes ("" = only drop Ongoing)
BACKFILL_DRAFTS = os.getenv("BACKFILL_DRAFTS", "0") == "1"         # refill existing Draft posts with missing sections
BACKFILL_MAX = int(os.getenv("BACKFILL_MAX", "5"))                 # max drafts to refill per run

STATE_FILE = Path("state.json")
THUMB_DIR = Path("thumbs")
PREVIEW_DIR = Path("preview")
ANILIST = "https://graphql.anilist.co"
BLOGGER = "https://www.googleapis.com/blogger/v3"

# --------------------------------------------------------------------------
# AniList
# --------------------------------------------------------------------------
LIST_Q = """
query ($status: MediaStatus) {
  Page(page: 1, perPage: 50) {
    media(type: ANIME, status: $status, sort: POPULARITY_DESC, isAdult: false,
          format_in: [TV, TV_SHORT, MOVIE, ONA]) {
      id popularity status startDate { year month day }
    }
  }
}"""

LIGHT_Q = """
query ($ids: [Int]) {
  Page(page: 1, perPage: 50) {
    media(id_in: $ids, type: ANIME) {
      id format status episodes duration
      startDate { year month day }
      endDate { year month day }
      nextAiringEpisode { episode airingAt }
      airingSchedule(perPage: 60) { nodes { episode airingAt } }
    }
  }
}"""

MEDIA_FIELDS = """
  id idMal siteUrl popularity format status episodes duration season seasonYear source genres synonyms
  bannerImage
  description(asHtml: false)
  trailer { id site }
  title { romaji english native }
  startDate { year month day }
  endDate { year month day }
  coverImage { extraLarge }
  studios(isMain: true) { nodes { name } }
  staff(perPage: 25, sort: RELEVANCE) { edges { role node { name { full } } } }
  characters(perPage: 8, sort: [ROLE, RELEVANCE]) {
    edges { role node { name { full } } voiceActors(language: JAPANESE) { name { full } } }
  }
  externalLinks { site url type }
  nextAiringEpisode { episode airingAt }
  airingSchedule(perPage: 60) { nodes { episode airingAt } }
"""
DETAIL_Q = "query ($id: Int) { Media(id: $id, type: ANIME) {" + MEDIA_FIELDS + "} }"
SEARCH_MEDIA_Q = "query ($q: String) { Page(page: 1, perPage: 1) { media(search: $q, type: ANIME, isAdult: false) {" + MEDIA_FIELDS + "} } }"


def gql(query, variables):
    for _ in range(5):
        r = requests.post(ANILIST, json={"query": query, "variables": variables}, timeout=30)
        if r.status_code == 429:
            time.sleep(int(r.headers.get("Retry-After", "30")))
            continue
        r.raise_for_status()
        data = r.json()
        if data.get("errors"):
            raise RuntimeError(data["errors"])
        return data["data"]
    raise RuntimeError("AniList rate limit, try again later")


# --------------------------------------------------------------------------
# Small helpers
# --------------------------------------------------------------------------
def esc(s):
    return html.escape(str(s))


def clean_text(s, max_len=200):
    if not s:
        return ""
    s = re.sub(r"[\x00-\x1f\x7f]+", " ", str(s))
    s = re.sub(r"\s+", " ", s).strip()
    if len(s) > max_len:
        s = s[:max_len].rsplit(" ", 1)[0].strip() or s[:max_len].strip()
    return s


def fmt_date(d):
    if not d or not d.get("year"):
        return None
    y, mo, da = d["year"], d.get("month"), d.get("day")
    if mo and da:
        return datetime(y, mo, da).strftime("%B %d, %Y").replace(" 0", " ")
    if mo:
        return datetime(y, mo, 1).strftime("%B %Y")
    return str(y)


def main_title(m):
    t = m["title"]
    return clean_text(t.get("english") or t.get("romaji") or t.get("native") or f"Anime {m['id']}", 150)


def kind_of(m):
    if m["status"] == "RELEASING":
        return "airing"
    sd = m.get("startDate") or {}
    return "upcoming" if sd.get("year") and sd.get("month") else "announced"


def studio_of(m):
    nodes = (m.get("studios") or {}).get("nodes") or []
    return clean_text(nodes[0]["name"], 80) if nodes else None


def slugify(s):
    return re.sub(r"[^a-z0-9]+", "-", s.lower()).strip("-")


# ---- duplicate detection: "Season 2" == "2nd Season" == "Second Season" ----------------
_NUM_WORDS = {"second": "2", "third": "3", "fourth": "4", "fifth": "5", "sixth": "6"}
_SEASON_MARK = re.compile(r"season\s*\d|\d(?:st|nd|rd|th)\s+season|part\s*\d", re.I)
_BAD_TAIL = re.compile(r"(season(?!1(?!\d))|part|cour|\d)")


def norm_title(s):
    s = (s or "").lower()
    s = re.sub(r"\b(second|third|fourth|fifth|sixth)\s+season\b", lambda x: f"season {_NUM_WORDS[x.group(1)]}", s)
    s = re.sub(r"\b(\d+)(?:st|nd|rd|th)\s+season\b", r"season \1", s)
    s = re.sub(r"\bs(\d)\b", r"season \1", s)
    return re.sub(r"[\W_]+", "", s)


def title_variants(titles):
    out = set()
    for t in titles:
        if not t:
            continue
        n = norm_title(t)
        if len(n) >= 4:
            out.add(n)
        pre = re.split(r"\s*[:：]\s*|\s+[-–—]\s+", str(t), maxsplit=1)[0]
        if pre != t and _SEASON_MARK.search(pre):
            pn = norm_title(pre)
            if len(pn) >= 4:
                out.add(pn)
    return out


def anime_variants(m):
    t = m["title"]
    return title_variants([t.get("english"), t.get("romaji"), t.get("native")] + list(m.get("synonyms") or [])[:5])


def _season_set(n):
    return {int(x) for x in re.findall(r"season(\d+)", n)} - {1}


def primary_seasons(m):
    t = m["title"]
    out = set()
    for x in (t.get("english"), t.get("romaji")):
        out |= _season_set(norm_title(x))
    return out


def titles_match(titles, m):
    if not (title_variants(titles) & anime_variants(m)):
        return False
    seen = set()
    for t in titles:
        seen |= _season_set(norm_title(t))
    return seen == primary_seasons(m)


def find_post(index, m):
    vs = [v for v in anime_variants(m) if len(v) >= 6]
    want = primary_seasons(m)
    for p in index.values():
        pn = p["_n"]
        if _season_set(pn) != want:
            continue
        for v in vs:
            i = pn.find(v)
            while i >= 0:
                if not _BAD_TAIL.match(pn[i + len(v):]):
                    return p
                i = pn.find(v, i + 1)
    return None


def signature(m):
    n = m.get("nextAiringEpisode") or {}
    sd = m.get("startDate") or {}
    ed = m.get("endDate") or {}
    return "|".join(
        str(x) for x in (m["status"], n.get("episode"), n.get("airingAt"),
                         sd.get("year"), sd.get("month"), sd.get("day"),
                         ed.get("year"), ed.get("month"), ed.get("day"),
                         m.get("episodes"), m.get("duration"))
    )


def status_text(m):
    s = m["status"]
    if s == "RELEASING":
        n = m.get("nextAiringEpisode")
        if n and n["episode"] > 1:
            return f"Currently airing (Episode {n['episode'] - 1} released)"
        return "Currently airing"
    if s == "FINISHED":
        e = fmt_date(m.get("endDate"))
        return f"Completed (finished airing {e})" if e else "Completed"
    if s == "NOT_YET_RELEASED":
        d = fmt_date(m.get("startDate"))
        return f"Upcoming, expected {d}" if d else "Announced, release date not confirmed"
    if s == "CANCELLED":
        return "Cancelled"
    return "Status not confirmed"


def status_span(m):
    return f'<span id="adx-status">{esc(status_text(m))}</span>'


def schedule_html(m):
    nodes = (m.get("airingSchedule") or {}).get("nodes") or []
    is_series = m.get("format") in ("TV", "TV_SHORT", "ONA")
    if is_series and m["status"] in ("RELEASING", "NOT_YET_RELEASED") and nodes:
        now = time.time()
        rows = "".join(
            "<tr><td>Episode {}</td><td>{}</td><td>{}</td></tr>".format(
                n["episode"],
                datetime.fromtimestamp(n["airingAt"], timezone.utc).strftime("%B %d, %Y").replace(" 0", " "),
                "Released" if n["airingAt"] <= now else "Upcoming",
            )
            for n in sorted(nodes, key=lambda x: x["episode"])
        )
        body = (
            '<table border="1" cellpadding="8" style="border-collapse:collapse;width:100%">'
            "<tr><th>Episode</th><th>Release Date (UTC)</th><th>Status</th></tr>"
            + rows + "</table>"
            "<p><i>Dates are in UTC and may differ by region and platform. "
            "Schedules can change.</i></p>"
        )
    elif m["status"] == "FINISHED":
        body = "<p>This anime has finished airing.</p>"
    elif m.get("format") == "MOVIE":
        body = "<p>This is a movie, so there is no weekly episode schedule.</p>"
    else:
        body = "<p>The episode schedule has not been announced yet.</p>"
    return f'<div id="adx-schedule">{body}</div>'


def live_values(m):
    return {
        "adx-premiere": fmt_date(m.get("startDate")) or "Not confirmed",
        "adx-episodes": str(m["episodes"]) if m.get("episodes") else "Not announced",
        "adx-enddate": fmt_date(m.get("endDate")) or "Not announced",
        "adx-duration": f"{m['duration']} minutes" if m.get("duration") else "Not announced",
    }


def live_span(sid, value):
    return f'<span id="{sid}">{esc(value)}</span>'


def lis(label, sid, value):
    return f"<li><b>{label}:</b> {live_span(sid, value)}</li>" if value else ""


def adopt_block(m):
    return ('<div id="adx-live" style="border:1px solid #3b6fd4;background:#eef3ff;padding:10px 14px;margin:12px 0">'
            f"<b>📡 Live Status:</b> {status_span(m)}"
            f"<h3>Episode Release Schedule</h3>{schedule_html(m)}</div>")


def apply_updates(content, m):
    sch, st = schedule_html(m), status_span(m)
    content, n1 = re.subn(r'<div[^>]*id=["\']adx-schedule["\'][^>]*>.*?</div>',
                          lambda _: sch, content, flags=re.S)
    content, n2 = re.subn(r'<span[^>]*id=["\']adx-status["\'][^>]*>.*?</span>',
                          lambda _: st, content, flags=re.S)
    n3 = 0
    for sid, val in live_values(m).items():
        span = live_span(sid, val)
        content, n = re.subn(r'<span[^>]*id=["\']' + sid + r'["\'][^>]*>.*?</span>',
                             lambda _: span, content, flags=re.S)
        n3 += n
    return content, n1 + n2 + n3


def adopt_into(content, m):
    block = adopt_block(m)
    h = re.search(r"<h[1-4][ >]", content)
    return (content[:h.start()] + block + content[h.start():]) if h else (block + content)


# --------------------------------------------------------------------------
# Thumbnail (Option B: branded, generated with Pillow)
# --------------------------------------------------------------------------
TAGS = {"airing": "NOW AIRING", "upcoming": "UPCOMING ANIME", "announced": "JUST ANNOUNCED"}
GOLD = (255, 193, 7)


def font(size):
    for p in ("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
              "DejaVuSans-Bold.ttf", "arialbd.ttf", "Arial Bold.ttf"):
        try:
            return ImageFont.truetype(p, size)
        except OSError:
            continue
    return ImageFont.load_default()


def wrap(d, text, f, maxw):
    lines, cur = [], ""
    for w in text.split():
        t = (cur + " " + w).strip()
        if d.textlength(t, font=f) <= maxw:
            cur = t
        else:
            if cur:
                lines.append(cur)
            cur = w
    lines.append(cur)
    return lines


def make_thumb(m, kind, title):
    THUMB_DIR.mkdir(exist_ok=True)
    out = THUMB_DIR / f"{m['id']}.jpg"
    if out.exists():
        return out
    r = requests.get(m["coverImage"]["extraLarge"], timeout=60)
    r.raise_for_status()
    poster = Image.open(io.BytesIO(r.content)).convert("RGB")

    W, H = 1200, 630
    bg = poster.resize((W, max(H, int(poster.height * W / poster.width))))
    top = (bg.height - H) // 2
    bg = bg.crop((0, top, W, top + H)).filter(ImageFilter.GaussianBlur(28))
    bg = Image.blend(bg, Image.new("RGB", (W, H), (8, 8, 20)), 0.62)

    ph = 510
    pw = int(poster.width * ph / poster.height)
    bg.paste(poster.resize((pw, ph)), (60, 60))

    d = ImageDraw.Draw(bg)
    x0 = 60 + pw + 50
    maxw = W - x0 - 50

    tag_f = font(26)
    tag = TAGS[kind]
    tw = d.textlength(tag, font=tag_f)
    d.rounded_rectangle((x0, 70, x0 + tw + 36, 118), radius=12, fill=GOLD)
    d.text((x0 + 18, 76), tag, font=tag_f, fill=(20, 20, 30))

    size = 76
    while True:
        f = font(size)
        lines = wrap(d, title, f, maxw)
        if (len(lines) <= 4 and len(lines) * (size + 10) <= 300) or size <= 38:
            break
        size -= 4
    y = 145
    for line in lines[:4]:
        d.text((x0, y), line, font=f, fill=(255, 255, 255))
        y += size + 10

    studio = studio_of(m)
    sub = " | ".join(x for x in (studio, f"{m['season'].title()} {m['seasonYear']}"
                                 if m.get("season") and m.get("seasonYear") else None) if x)
    if sub:
        d.text((x0, y + 8), sub, font=font(28), fill=(200, 200, 215))

    d.line((x0, H - 105, x0 + 90, H - 105), fill=GOLD, width=5)
    d.text((x0, H - 90), BRAND.upper(), font=font(34), fill=GOLD)

    bg.save(out, "JPEG", quality=88)
    return out


def git_push(path, msg):
    if not os.getenv("GITHUB_ACTIONS") or DRY_RUN:
        return
    subprocess.run(["git", "add", str(path)], check=True)
    staged = subprocess.run(["git", "diff", "--cached", "--quiet"])
    if staged.returncode == 0:
        return
    subprocess.run(["git", "commit", "-m", clean_text(msg, 120)], check=True)
    pushed = subprocess.run(["git", "push"])
    if pushed.returncode != 0:
        subprocess.run(["git", "pull", "--rebase", "--autostash"], check=True)
        subprocess.run(["git", "push"], check=True)
    time.sleep(5)


def thumb_url(path):
    base = os.getenv("THUMB_BASE_URL")
    if not base:
        repo = os.getenv("GITHUB_REPOSITORY", "USER/REPO")
        branch = os.getenv("GITHUB_REF_NAME", "main")
        base = f"https://raw.githubusercontent.com/{repo}/{branch}/thumbs"
    return f"{base}/{path.name}"


# --------------------------------------------------------------------------
# Post builder (follows the AnimeDex World master format)
# --------------------------------------------------------------------------
ROLE_MAP = [
    ("Original Creator", "Author / Creator"), ("Original Story", "Author / Creator"),
    ("Director", "Director"), ("Series Composition", "Series Composition"),
    ("Script", "Scriptwriter"), ("Original Character", "Original Character Designer"),
    ("Character Design", "Character Designer"), ("Music", "Music Composer"),
]
KIND_LABEL = {"airing": "Ongoing", "upcoming": "Upcoming", "announced": "Upcoming"}
TITLE_PATTERNS = {
    "airing": ["{t} Episode Schedule, Cast & Where to Watch",
               "{t}: Release Schedule, Story & Streaming Guide",
               "{t} Anime Guide: Episodes, Cast & Streaming"],
    "upcoming": ["{t} Release Date, Cast, Studio & Everything We Know",
                 "{t}: Premiere Date, Story & Staff Details",
                 "{t} Anime Release Info: Date, Cast & Trailer"],
    "announced": ["{t} Announced: Studio, Cast & Release Info",
                  "{t} Anime Announcement: What We Know So Far",
                  "{t}: Confirmed Details & Latest Updates"],
}


def ph(text):
    return ('<div style="border:2px dashed #e0a800;background:#fff8e1;padding:12px;'
            'margin:12px 0;color:#7a5b00"><b>✍️ WRITE HERE (delete this box):</b> '
            + esc(text) + "</div>")


def ai_paras(ai, key):
    return "".join(f"<p>{esc(p)}</p>" for p in ((ai or {}).get(key) or []))


def li(label, value):
    return f"<li><b>{label}:</b> {esc(value)}</li>" if value else ""


def staff_map(m):
    found = {}
    for e in (m.get("staff") or {}).get("edges") or []:
        role = (e.get("role") or "").lower()
        for key, label in ROLE_MAP:
            if role.startswith(key.lower()):
                found.setdefault(label, e["node"]["name"]["full"])
                break
    return found


def streaming_links(m):
    return [l for l in (m.get("externalLinks") or []) if l.get("type") == "STREAMING"]


def build_labels(m, kind, title):
    t = m["title"]
    cand = [KIND_LABEL[kind], "Anime"]
    if m.get("format") == "MOVIE":
        cand.append("Movies")
    cand += [title, t.get("native"), studio_of(m)]
    cand += list(m.get("genres") or [])
    if m.get("season") and m.get("seasonYear"):
        cand.append(f"{m['season'].title()} {m['seasonYear']} Anime")
    cand += ["Anime News", "Anime Release Date"]
    for e in (m.get("characters") or {}).get("edges") or []:
        if e["role"] == "MAIN":
            cand.append(e["node"]["name"]["full"])
            break
    labels, seen, total = [], set(), 0
    for c in cand:
        c = clean_text(str(c).replace(",", " "), 80) if c else ""
        if not c or c.lower() in seen or total + len(c) + 1 > 180 or len(labels) >= 15:
            continue
        seen.add(c.lower())
        labels.append(c)
        total += len(c) + 1
    return labels or ["Anime", KIND_LABEL[kind]]


def search_desc(t):
    d = f"{t} anime guide: release date, story, cast, studio and where to watch. Latest details from {BRAND}."
    return d if len(d) <= 150 else d[:150].rsplit(" ", 1)[0]


def build_post(m, kind, thumb, ai=None):
    t = main_title(m)
    tt = m["title"]
    is_movie = m.get("format") == "MOVIE"
    studio = studio_of(m)
    staff = staff_map(m)
    premiere = fmt_date(m.get("startDate"))
    slug = slugify(t) or slugify(tt.get("romaji") or "") or f"anime-{m['id']}"
    slug = slug[:60].rstrip("-")
    seo_title = clean_text(TITLE_PATTERNS[kind][m["id"] % 3].format(t=t), 150)
    labels = build_labels(m, kind, t)
    streams = streaming_links(m)
    src = (m.get("source") or "").replace("_", " ").title()
    fmt_label = {"TV": "TV", "TV_SHORT": "TV Short", "MOVIE": "Movie", "ONA": "ONA"}.get(m.get("format"), m.get("format"))
    edges = (m.get("characters") or {}).get("edges") or []
    main_char = next((e["node"]["name"]["full"] for e in edges if e["role"] == "MAIN"), None)

    hero = (f'<div class="separator" style="clear:both;text-align:center;"><img alt="{esc(t)} anime thumbnail" '
            f'src="{thumb}" width="1200" height="630" style="max-width:100%;height:auto"/></div>')

    ov = ["<ul>",
          li("Japanese Title", tt.get("native")), li("English Title", tt.get("english")),
          li("Romaji Title", tt.get("romaji")),
          li("Alternative Title", ", ".join((m.get("synonyms") or [])[:3])),
          li("Original Work", src)]
    for k in ("Author / Creator", "Director", "Series Composition", "Scriptwriter",
              "Character Designer", "Original Character Designer", "Music Composer"):
        ov.append(li(k, staff.get(k)))
    ov += [li("Animation Studio", studio), li("Genre", ", ".join(m.get("genres") or [])),
           li("Anime Format", fmt_label)]
    if m.get("season") and m.get("seasonYear"):
        ov.append(li("Season", f"{m['season'].title()} {m['seasonYear']}"))
    if is_movie:
        ov.append(lis("Runtime", "adx-duration", f"{m['duration']} minutes" if m.get("duration") else None))
        ov.append(lis("Release Date", "adx-premiere", premiere))
    else:
        ov.append(lis("Total Episodes", "adx-episodes", str(m["episodes"]) if m.get("episodes") else None))
        ov.append(lis("Episode Duration", "adx-duration", f"{m['duration']} minutes" if m.get("duration") else None))
        ov.append(lis("Premiere Date", "adx-premiere", premiere))
        ov.append(lis("Final Episode Date", "adx-enddate", fmt_date(m.get("endDate"))))
    ov.append(li("Streaming Platform", ", ".join(sorted({l['site'] for l in streams}))))
    ov.append(f"<li><b>Broadcast Status:</b> {status_span(m)}</li></ul>")
    overview = "<h2>🃏 Anime Overview</h2>" + "".join(ov)

    fw = "anime movie" if is_movie else "anime series"
    s = f"{esc(t)} is an {fw}"
    if studio:
        s += f" produced by {esc(studio)}"
    s += (". The premiere date is listed as " + live_span("adx-premiere", premiere) if premiere
          else ". An official premiere date has not been confirmed yet")
    intro = "<h2>🌟 Introduction</h2>" + (ai_paras(ai, "introduction") or (
        "<p>" + s + ".</p>"
        + ph("3-5 paragraphs: source/franchise, central attraction, studio, link to previous "
             "seasons, why fans should care. Include the English title in the opening paragraph. No major spoilers.")))

    story = "<h2>📖 Story Overview</h2>" + (ai_paras(ai, "story") or ph(
        "4-7 paragraphs: world, protagonist, background, central conflict, supporting "
        "characters, unique elements, themes. Spoiler-conscious. For upcoming anime use only "
        "officially confirmed story information."))

    if edges:
        parts = []
        for i, e in enumerate(edges[:6], 1):
            name = e["node"]["name"]["full"]
            va = ", ".join(v["name"]["full"] for v in e.get("voiceActors") or [])
            role = {"MAIN": "Main Character", "SUPPORTING": "Supporting Character"}.get(e["role"], "Character")
            parts.append(f"<h3>{i}. {esc(name)}</h3><ul>{li('Role', role)}{li('Voice Actor (Japanese)', va)}</ul>"
                         + (f"<p>{esc(ai['characters'][name])}</p>" if name in ((ai or {}).get("characters") or {})
                            else ph("Personality, abilities, background, relationships and development of this character.")))
        chars = "<h2>⚔️ Main Characters</h2>" + "".join(parts)
    else:
        chars = "<h2>⚔️ Main Characters</h2>" + ph("Character details are not available yet. Add only confirmed characters.")

    rows = "".join(
        f"<tr><td>{esc(e['node']['name']['full'])}</td><td>{esc(', '.join(v['name']['full'] for v in e['voiceActors']))}</td></tr>"
        for e in edges if e.get("voiceActors"))
    cast_body = ai_paras(ai, "cast_notes") or ph("1-2 paragraphs on notable cast members. Add the English dub cast only if officially confirmed.")
    cast = "<h2>🎙️ Voice Actors &amp; Cast</h2>" + (
        ('<table border="1" cellpadding="8" style="border-collapse:collapse;width:100%">'
         "<tr><th>Character</th><th>Japanese Voice Actor</th></tr>" + rows + "</table>") if rows else ""
    ) + cast_body

    anim = "<h2>🎨 Animation &amp; Visual Quality</h2>" + (ai_paras(ai, "animation") or ph(
        "3-5 paragraphs: studio quality, character designs, backgrounds, action, CGI, color, strengths and limits."))
    music = "<h2>🎵 Opening &amp; Ending Theme Songs</h2>" + (ai_paras(ai, "music_notes") or ph(
        "Opening: song / artist / composer. Ending: song / artist / composer. If not announced, say so clearly."))

    g = [(f"{t} anime poster", f"{slug}-anime-poster.jpg"),
         (f"{main_char} character visual from {t}" if main_char else f"Main character visual from {t}", f"{slug}-main-character.jpg"),
         (f"Main characters from {t} anime", f"{slug}-characters.jpg"),
         (f"{t} promotional artwork", f"{slug}-promotional-art.jpg"),
         (f"{t} trailer screenshot", f"{slug}-trailer-screenshot.jpg")]
    gallery = ("<h2>🖼️ Screenshot &amp; Visual Gallery</h2>"
               + (ai_paras(ai, "gallery_notes") or "")
               + ph("Add 4-8 images (poster, character, promo art, trailer shot). Only call an image official if the source is verified. "
                    "Suggested alt text / filename: " + " | ".join(f"{a} ({f})" for a, f in g)))

    dub = ("<h2>🌐 Dub &amp; Sub Status</h2><p><b>Japanese Audio:</b> Original Japanese audio.</p>"
           + (ai_paras(ai, "dub_sub_notes") or ph(
               "English Subtitles / English Dub / other languages: Confirmed, Available or Not announced. "
               "Regional availability differs from worldwide availability.")))

    if streams:
        items = "".join(f'<li><a href="{esc(l["url"])}" target="_blank" rel="noopener">{esc(l["site"])}</a></li>' for l in streams)
        watch = (f"<h2>📺 Where to Watch {esc(t)}</h2><ul>{items}</ul>"
                 "<p><i>Availability may vary by region.</i></p>")
    else:
        watch = (f"<h2>📺 Where to Watch {esc(t)}</h2>"
                 "<p>No official streaming platform has been confirmed yet.</p>"
                 + ph("Add confirmed platforms, regional availability and official links when announced."))
    watch += ai_paras(ai, "watch_notes")

    vals = live_values(m)
    rel = ["<h2>📅 Release Date &amp; Episode Information</h2><ul>"]
    rel.append(lis("Release Date" if is_movie else "Premiere Date", "adx-premiere", vals["adx-premiere"]))
    if not is_movie:
        rel.append(lis("Total Episodes", "adx-episodes", vals["adx-episodes"]))
        rel.append(lis("Final Episode Date", "adx-enddate", vals["adx-enddate"]))
    rel.append(lis("Runtime" if is_movie else "Episode Duration", "adx-duration", vals["adx-duration"]))
    rel.append(f"<li><b>Current Status:</b> {status_span(m)}</li></ul>")
    release = "".join(rel) + "<h3>Episode Release Schedule</h3>" + schedule_html(m)

    ww = (ai or {}).get("worth_watching") or []
    worth = "<h2>🔥 What Makes This Anime Worth Watching?</h2>" + (
        "".join(f"<h3>{i}. {esc(w['heading'])}</h3><p>{esc(w['text'])}</p>" for i, w in enumerate(ww, 1))
        or ph("4-6 highlights, each with its own heading. Match them to the real genre."))
    ach = "<h2>🏆 Achievements &amp; Popularity</h2>" + (ai_paras(ai, "achievements_notes") or ph(
        "Only verified awards, sales, rankings and announcements. Never invent numbers."))
    fan = "<h2>💬 Fan Reaction &amp; AnimeDex World Review</h2>" + (ai_paras(ai, "fan_review_notes") or ph(
        "A. Fan Reaction (real community sources only, no made-up comments). B. Your review: story, characters, "
        "animation, soundtrack, pacing, entertainment value, then 'Our Verdict'."))

    faq = [(f"Which studio animated {t}?",
            esc(f"{t} is animated by {studio}.") if studio else "The animation studio has not been officially confirmed yet.")]
    if src:
        faq.append((f"What is {t} based on?",
                    esc("It is an original anime." if src == "Original" else f"{t} is based on a {src.lower()}.")))
    if not is_movie:
        faq.append((f"How many episodes does {t} have?", "Total episodes: " + live_span("adx-episodes", vals["adx-episodes"]) + "."))
    faq.append((f"When does {t} release?",
                ("Release date: " if is_movie else "Premiere date: ") + live_span("adx-premiere", vals["adx-premiere"]) + "."))
    faq.append((f"Where can I watch {t}?",
                esc(", ".join(sorted({l['site'] for l in streams})) + " (availability varies by region).") if streams
                else "No official streaming platform has been confirmed yet."))
    extra_faq = "".join(
        f"<h3>Q{len(faq) + i}. {esc(x['q'])}</h3><p>{esc(x['a'])}</p>"
        for i, x in enumerate((ai or {}).get("faq_extras") or [], 1)
    )
    faq_html = "<h2>❓ Frequently Asked Questions (FAQ)</h2>" + "".join(
        f"<h3>Q{i}. {esc(q)}</h3><p>{a}</p>" for i, (q, a) in enumerate(faq, 1)) + extra_faq
    if not extra_faq:
        faq_html += ph("Add 2-5 more questions: Is it worth watching? Is there an English dub? Will there be another season? Watch order?")

    final = ("<h2>🎯 Final Thoughts</h2>"
             + (ai_paras(ai, "final_thoughts") or ph("2-3 paragraphs: overall appeal, strengths, target audience, worth watching or not."))
             + f"<p><b><i>{esc(BRAND_LINE)}</i></b></p>")

    seo = ('<div style="border:2px solid #3b6fd4;background:#eef3ff;padding:14px;margin:16px 0">'
           "<h2>🔎 SEO Details</h2>"
           "<p><b>Copy these into Blogger post settings, then delete this whole box before publishing.</b></p><ul>"
           f"<li><b>SEO Title:</b> {esc(seo_title)}</li>"
           f"<li><b>Custom Permalink:</b> {esc(slug)}</li>"
           f"<li><b>Search Description:</b> {esc(search_desc(t))}</li>"
           f"<li><b>Labels (already added):</b> {esc(', '.join(labels))}</li>"
           "<li><b>Suggested Internal Links:</b> previous season, sequel, similar-genre anime, recommendation lists</li>"
           f"<li><b>Featured Image Alt Text:</b> {esc(t)} anime thumbnail</li>"
           f"<li><b>Gallery Alt Text / Filenames:</b> {esc(' | '.join(f'{a} ({f})' for a, f in g))}</li>"
           "</ul></div>")

    sections = [overview, intro, story, chars, cast, anim, music, gallery, dub, watch, release,
                worth, ach, fan, faq_html, final, seo]
    banner = ""
    if ai:
        banner = ('<div style="border:2px solid #d9534f;background:#fdecea;padding:12px;margin:12px 0;color:#7a1f1a">'
                  "<b>🤖 AI-DRAFTED TEXT:</b> Article sections were written by AI from AniList/Jikan facts. "
                  "Check every fact against official sources, fix anything wrong, then delete this box.</div>")
    content = hero + banner + "<hr/>".join(sections)
    return seo_title, content, labels


# --------------------------------------------------------------------------
# Blogger
# --------------------------------------------------------------------------
class Blog:
    def __init__(self):
        r = requests.post("https://oauth2.googleapis.com/token", data={
            "client_id": os.environ["G_CLIENT_ID"],
            "client_secret": os.environ["G_CLIENT_SECRET"],
            "refresh_token": os.environ["G_REFRESH_TOKEN"],
            "grant_type": "refresh_token"}, timeout=30)
        r.raise_for_status()
        self.s = requests.Session()
        self.s.headers["Authorization"] = "Bearer " + r.json()["access_token"]
        self.id = os.getenv("BLOG_ID") or self._resolve()

    def _resolve(self):
        url = os.getenv("BLOG_URL", "https://animedexworld.blogspot.com/")
        r = self.s.get(f"{BLOGGER}/blogs/byurl", params={"url": url}, timeout=30)
        r.raise_for_status()
        return r.json()["id"]

    def create_draft(self, title, content, labels):
        r = self.s.post(
            f"{BLOGGER}/blogs/{self.id}/posts",
            params={"isDraft": "true"},
            json={"kind": "blogger#post", "title": title, "content": content, "labels": labels},
            timeout=60,
        )
        if not r.ok:
            raise RuntimeError(f"{r.status_code} {r.reason}: {r.text[:500]}")
        return r.json()

    def list_posts(self):
        posts, token = [], None
        while True:
            params = {"status": ["live", "draft", "scheduled"], "fetchBodies": "false",
                      "maxResults": 500, "view": "ADMIN"}
            if token:
                params["pageToken"] = token
            r = self.s.get(f"{BLOGGER}/blogs/{self.id}/posts", params=params, timeout=60)
            r.raise_for_status()
            d = r.json()
            posts += d.get("items", [])
            token = d.get("nextPageToken")
            if not token:
                return posts

    def get(self, post_id):
        return self.s.get(f"{BLOGGER}/blogs/{self.id}/posts/{post_id}", params={"view": "ADMIN"}, timeout=30)

    def patch(self, post_id, content=None, labels=None):
        body = {}
        if content is not None:
            body["content"] = content
        if labels is not None:
            body["labels"] = labels
        r = self.s.patch(f"{BLOGGER}/blogs/{self.id}/posts/{post_id}", json=body, timeout=60)
        r.raise_for_status()


# --------------------------------------------------------------------------
# State + main flow
# --------------------------------------------------------------------------
def load_state():
    return json.loads(STATE_FILE.read_text(encoding="utf-8")) if STATE_FILE.exists() else {}


def save_state(state):
    STATE_FILE.write_text(json.dumps(state, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def fix_labels(labels, m):
    new = list(labels)
    if m["status"] == "RELEASING":
        new = ["Ongoing" if l == "Upcoming" else l for l in new]
    elif m["status"] == "FINISHED":
        new = [l for l in new if l not in ("Ongoing", "Upcoming")]
        if FINISHED_LABEL:
            new.append(FINISHED_LABEL)
    elif m["status"] == "CANCELLED":
        new = [l for l in new if l not in ("Ongoing", "Upcoming")]
    return list(dict.fromkeys(new))


def update_tracked(blog, state):
    def tracked(v):
        if v.get("deleted") or v.get("done") or v.get("noadopt"):
            return False
        if v.get("external"):
            return ADOPT_MANUAL_POSTS
        return not v.get("skip")

    ids = [int(k) for k, v in state.items() if tracked(v)]
    for i in range(0, len(ids), 50):
        for m in gql(LIGHT_Q, {"ids": ids[i:i + 50]})["Page"]["media"]:
            entry = state[str(m["id"])]
            sig = signature(m)
            needs_adopt = entry.get("external") and not entry.get("adopted")
            if entry.get("sig") == sig and not needs_adopt:
                continue
            print(f"update: {entry.get('title')} ({sig})")
            if DRY_RUN:
                continue
            r = blog.get(entry["post_id"])
            if r.status_code == 404:
                entry["deleted"] = True
                print("  post not found, no longer tracking")
                save_state(state)
                continue
            r.raise_for_status()
            post = r.json()
            old = post.get("content", "")
            new, n = apply_updates(old, m)
            if n == 0 and entry.get("external"):
                new = adopt_into(old, m)
                print("  hand-written post adopted: live status box added")
            elif n == 0:
                print("  auto-update markers missing in post, content skipped")
            if entry.get("external"):
                entry["adopted"] = True
            labels = post.get("labels") or []
            new_labels = fix_labels(labels, m)
            if new != old or new_labels != labels:
                blog.patch(entry["post_id"],
                           new if new != old else None,
                           new_labels if new_labels != labels else None)
            entry["sig"] = sig
            if m["status"] in ("FINISHED", "CANCELLED"):
                entry["done"] = True
            save_state(state)


BUDGET = {"left": MAX_NEW_PER_RUN}
POSTS_INDEX = {}


def build_posts_index(blog):
    idx = {}
    for p in blog.list_posts():
        idx[p["id"]] = {"id": p["id"], "title": p.get("title", ""), "url": p.get("url"),
                        "status": p.get("status"), "_n": norm_title(p.get("title"))}
    return idx


def make_draft(blog, state, m, kind):
    title = main_title(m)
    try:
        path = make_thumb(m, kind, title)
        git_push(path, f"thumbnail: {title}")
        url = thumb_url(path)
    except Exception as e:
        print("  thumbnail failed, using AniList cover:", e)
        url = m["coverImage"]["extraLarge"]
    ai = None
    try:
        import writer
        ai = writer.write_sections(m, kind, sys.modules[__name__])
    except Exception as e:
        print("  writer skipped:", e)
    seo_title, content, labels = build_post(m, kind, url, ai)
    if DRY_RUN:
        PREVIEW_DIR.mkdir(exist_ok=True)
        (PREVIEW_DIR / f"{m['id']}.html").write_text(f"<h1>{esc(seo_title)}</h1>" + content, encoding="utf-8")
        print(f"preview written: {title}")
        return
    try:
        post = blog.create_draft(seo_title, content, labels)
    except RuntimeError as e:
        if "400 " not in str(e):
            raise
        print(f"  draft 400 retry with minimal labels for {m['id']}: {e}")
        post = blog.create_draft(seo_title, content, ["Anime", KIND_LABEL[kind]])
    state[str(m["id"])] = {"post_id": post["id"], "title": title, "kind": kind, "sig": signature(m),
                           "created": datetime.now(timezone.utc).isoformat(timespec="seconds")}
    save_state(state)
    print(f"draft created: {title}")
    time.sleep(2)


def ensure_post(blog, state, m, kind):
    key = str(m["id"])
    if key in state:
        return "exists"
    match = find_post(POSTS_INDEX, m)
    if match:
        state[key] = {"post_id": match["id"], "title": clean_text(match.get("title"), 150), "kind": kind,
                      "external": True, "adopted": False, "sig": "",
                      "created": datetime.now(timezone.utc).isoformat(timespec="seconds")}
        if not DRY_RUN:
            save_state(state)
        print(f"post exists already, not duplicating: {main_title(m)} -> '{match['title']}'")
        return "linked"
    if BUDGET["left"] <= 0:
        return "budget"
    make_draft(blog, state, m, kind)
    BUDGET["left"] -= 1
    return "created"


def backfill_drafts(blog):
    if not BACKFILL_DRAFTS or not blog:
        return
    try:
        import writer
    except Exception as e:
        print("backfill: writer import failed:", e)
        return
    done = 0
    for p in POSTS_INDEX.values():
        if done >= BACKFILL_MAX:
            break
        if p.get("status") != "DRAFT":
            continue
        full = blog.get(p["id"]).json()
        content = full.get("content", "")
        if "WRITE HERE" not in content and "AI-DRAFTED TEXT" in content:
            continue
        title = clean_text(p.get("title", ""), 120)
        q = re.split(r"\s*[:–—-]\s*", title, maxsplit=1)[0].strip()
        if not q:
            continue
        res = gql(SEARCH_MEDIA_Q, {"q": q})["Page"]["media"]
        if not res:
            continue
        m = res[0]
        kind = kind_of(m)
        ai = writer.write_sections(m, kind, sys.modules[__name__])
        if not ai:
            continue
        thumb_path = THUMB_DIR / f"{m['id']}.jpg"
        thumb = thumb_url(thumb_path) if thumb_path.exists() else m["coverImage"]["extraLarge"]
        _, new_content, _ = build_post(m, kind, thumb, ai)
        for pat in (r'<div[^>]*id=["\']adx-schedule["\'][^>]*>.*?</div>',
                    r'<span[^>]*id=["\']adx-status["\'][^>]*>.*?</span>'):
            hit = re.search(pat, content, flags=re.S)
            if hit:
                new_content = re.sub(pat, lambda _, s=hit.group(0): s, new_content, flags=re.S)
        if not DRY_RUN:
            blog.patch(p["id"], content=new_content)
        print(f"backfill: updated draft '{title}'")
        done += 1


def create_new(blog, state):
    cands = []
    for status in ("RELEASING", "NOT_YET_RELEASED"):
        for c in gql(LIST_Q, {"status": status})["Page"]["media"]:
            k = kind_of(c)
            if str(c["id"]) not in state and (c.get("popularity") or 0) >= MIN_POPULARITY[k]:
                cands.append(c)
    cands.sort(key=lambda c: c["popularity"], reverse=True)

    made, failed, looked = 0, 0, 0
    for c in cands:
        if BUDGET["left"] <= 0 or looked >= 40:
            break
        looked += 1
        try:
            m = gql(DETAIL_Q, {"id": c["id"]})["Media"]
            if ensure_post(blog, state, m, kind_of(m)) == "created":
                made += 1
            time.sleep(1)
        except Exception as e:
            failed += 1
            print(f"FAILED {c['id']}: {e}", file=sys.stderr)
    return made, failed


def main():
    state = load_state()
    blog = None if DRY_RUN else Blog()
    if blog:
        try:
            POSTS_INDEX.update(build_posts_index(blog))
            print(f"blog: {len(POSTS_INDEX)} existing posts indexed")
        except Exception as e:
            BUDGET["left"] = 0
            print(f"WARNING: could not list existing posts ({e}); no new drafts this run", file=sys.stderr)
    update_tracked(blog, state)
    panel_failed = False
    try:
        import panel
        panel.sync(sys.modules[__name__], blog, state)
    except Exception as e:
        panel_failed = True
        print(f"PANEL SYNC FAILED: {e}", file=sys.stderr)
    backfill_drafts(blog)
    made, failed = create_new(blog, state)
    if panel_failed or (made == 0 and failed > 0):
        sys.exit(1)
    sys.exit(0)


if __name__ == "__main__":
    main()
