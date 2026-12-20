"""Keeps the "Upcoming Anime" admin panel (Google Apps Script API) in sync with AniList and the blog.

Every run (in this order):
 1. LINK    your hand-made rows to AniList (adds the AniList/MAL link) so they can be tracked.
            If the bot had already added a duplicate of one of your rows, the bot's copy is deleted.
 2. REMOVE  rows (with an AniList link) whose anime has started airing / finished.
 3. ADD     popular upcoming anime that are not in the panel yet (title variants such as
            "Season 2" = "2nd Season" are recognised, so no duplicates).
 4. FILL    blank fields (episodes, duration, age rating, banner, ...) from AniList + Jikan(MAL).
            Fields that already have a value are never overwritten.
 5. POSTS   make sure every row has one blog post: reuse a post you already wrote (live or draft),
            otherwise create a draft.
 6. URL     fill "AnimeDex Post URL" once the post is published.

Needs GitHub secrets PANEL_API_URL and PANEL_ADMIN_KEY. Without them this step is skipped.
Rows WITHOUT an AniList link that cannot be matched are never touched.
"""
import json
import os
import re
import time
from pathlib import Path

import requests

PANEL_STATE = Path("panel_state.json")
MAX_ADDS_PER_RUN = int(os.getenv("PANEL_MAX_ADDS", "10"))
MAX_DELETES_PER_RUN = 15      # safety brake
MAX_LINK_CHECKS = 10
MAX_FILL = 12
MAX_POST_CHECKS = 20
FILL_INTERVAL = 2 * 86400     # re-check a row for newly available details every 2 days
LINK_INTERVAL = 7 * 86400
LINK_MANUAL = os.getenv("PANEL_LINK_MANUAL", "1") == "1"

# Kept in sync with AniList even if the row already has a value (AniList is usually right about dates).
SYNC_DATES = ["releaseDate", "releaseMonth", "releaseYear", "releaseSeason"]
SYNC_OTHER = ["episodes", "duration"]

ANILIST_ID_RE = re.compile(r"anilist\.co/anime/(\d+)")
MAL_ID_RE = re.compile(r"myanimelist\.net/anime/(\d+)")
MONTHS = ["January", "February", "March", "April", "May", "June", "July",
          "August", "September", "October", "November", "December"]
FORMAT_MAP = {"TV": "TV", "TV_SHORT": "TV", "MOVIE": "Movie", "OVA": "OVA", "ONA": "ONA", "SPECIAL": "Special"}
FILLABLE = ["japaneseTitle", "alternativeTitle", "poster", "banner", "releaseDate", "releaseMonth",
            "releaseYear", "releaseSeason", "genres", "studio", "source", "episodes", "duration",
            "ageRating", "officialUrl", "trailerUrl", "malUrl", "anilistUrl"]

STATUS_Q = """
query ($ids: [Int]) {
  Page(page: 1, perPage: 50) { media(id_in: $ids, type: ANIME) { id status } }
}"""
SEARCH_Q = """
query ($q: String) {
  Page(page: 1, perPage: 5) {
    media(search: $q, type: ANIME, isAdult: false) {
      id idMal status synonyms title { romaji english native }
    }
  }
}"""


class Panel:
    def __init__(self, url, key):
        self.url, self.key = url, key

    def _post(self, payload):
        body = dict(payload, adminKey=self.key)
        r = requests.post(self.url, data=json.dumps(body), timeout=90)  # Apps Script redirects; requests follows
        r.raise_for_status()
        res = r.json()
        if not res.get("success"):
            raise RuntimeError(res.get("message") or "panel API refused the request")
        return res

    def list(self):
        r = requests.get(self.url, params={"action": "list"}, timeout=90)
        r.raise_for_status()
        res = r.json()
        if not res.get("success"):
            raise RuntimeError(res.get("message") or "panel list failed")
        return res.get("data") or []

    def add(self, rec):
        return self._post(dict(rec, action="add", id=""))

    def update(self, rec):
        return self._post(dict(rec, action="update"))

    def delete(self, entry_id):
        return self._post({"action": "delete", "id": entry_id})


# --------------------------------------------------------------------------
# extra data sources for fields AniList often lacks
# --------------------------------------------------------------------------
def jikan(mal_id):
    """MyAnimeList data through the free Jikan API. Returns {} on any problem."""
    if not mal_id:
        return {}
    for _ in range(2):
        try:
            r = requests.get(f"https://api.jikan.moe/v4/anime/{mal_id}", timeout=30)
            if r.status_code == 429:
                time.sleep(3)
                continue
            time.sleep(1)  # Jikan allows ~3 requests/second, 60/minute
            return (r.json().get("data") or {}) if r.status_code == 200 else {}
        except (requests.RequestException, ValueError):
            return {}
    return {}


def minutes(text):
    if not text:
        return ""
    hr = re.search(r"(\d+)\s*hr", text)
    mi = re.search(r"(\d+)\s*min", text)
    total = (int(hr.group(1)) * 60 if hr else 0) + (int(mi.group(1)) if mi else 0)
    return f"{total} min" if total else ""


def age_rating(rating):
    if not rating:
        return ""
    head = rating.split(" - ")[0].strip()
    return {"R": "R-17+", "Rx": "Rx"}.get(head, head)


def yt_thumb(video_id):
    for name in ("maxresdefault", "hqdefault"):
        url = f"https://img.youtube.com/vi/{video_id}/{name}.jpg"
        try:
            if requests.head(url, timeout=15).status_code == 200:
                return url
        except requests.RequestException:
            pass
    return ""


def norm(s):
    return re.sub(r"[^a-z0-9]+", "", str(s or "").lower())


def build_record(bot, m, kind):
    sd = m.get("startDate") or {}
    t = m["title"]
    title = bot.main_title(m)
    jk = jikan(m.get("idMal"))
    tr = m.get("trailer") or {}
    vid = tr["id"] if tr.get("site") == "youtube" and tr.get("id") else ""
    jk_trailer = ((jk.get("trailer") or {}).get("youtube_id")) or ""
    vid = vid or jk_trailer
    official = next((l["url"] for l in (m.get("externalLinks") or []) if l.get("site") == "Official Site"), "")
    poster = (m.get("coverImage") or {}).get("extraLarge") or \
        ((jk.get("images") or {}).get("jpg") or {}).get("large_image_url") or ""
    banner = m.get("bannerImage") or (yt_thumb(vid) if vid else "") or poster   # banner -> trailer picture -> poster
    genres = m.get("genres") or [g["name"] for g in (jk.get("genres") or [])]
    studio = bot.studio_of(m) or next((s["name"] for s in (jk.get("studios") or [])), "")
    episodes = m.get("episodes") or jk.get("episodes")
    duration = f"{m['duration']} min" if m.get("duration") else minutes(jk.get("duration"))
    return {
        "title": title,
        "japaneseTitle": t.get("native") or "",
        "alternativeTitle": t["romaji"] if t.get("romaji") and t["romaji"] != title else "",
        "poster": poster,
        "banner": banner,
        "releaseDate": bot.fmt_date(sd) or "",
        "releaseMonth": MONTHS[sd["month"] - 1] if sd.get("month") else "",
        "releaseYear": str(sd["year"]) if sd.get("year") else "",
        "releaseSeason": (m.get("season") or "").title(),
        "format": FORMAT_MAP.get(m.get("format"), "TV"),
        "genres": ", ".join(genres),
        "studio": studio,
        "source": (m.get("source") or "").replace("_", " ").title(),
        "episodes": str(episodes) if episodes else "",
        "duration": duration,
        "ageRating": age_rating(jk.get("rating")),
        "status": "Upcoming" if kind == "upcoming" else "Announced",
        "animeDexUrl": "",
        "officialUrl": official,
        "trailerUrl": f"https://www.youtube.com/watch?v={vid}" if vid else "",
        "malUrl": f"https://myanimelist.net/anime/{m['idMal']}" if m.get("idMal") else "",
        "anilistUrl": f"https://anilist.co/anime/{m['id']}",
        "displayOrder": 0,
        "featured": False,
    }


# --------------------------------------------------------------------------
def aid(e):
    mt = ANILIST_ID_RE.search(str(e.get("anilistUrl") or ""))
    return int(mt.group(1)) if mt else None


def mal_of(e):
    mt = MAL_ID_RE.search(str(e.get("malUrl") or ""))
    return mt.group(1) if mt else None


def blank(e, k):
    return not str(e.get(k) or "").strip()


def etitles(e):
    return [e.get("title"), e.get("japaneseTitle"), e.get("alternativeTitle")]


def load_ps():
    ps = json.loads(PANEL_STATE.read_text()) if PANEL_STATE.exists() else {}
    ps.setdefault("added", [])
    ps.setdefault("checked", {})
    ps.setdefault("link_checked", {})
    ps.setdefault("locked", [])   # row ids the bot must never change (add the row id here)
    return ps


def save_ps(ps):
    PANEL_STATE.write_text(json.dumps(ps, indent=2) + "\n")


def sync(bot, blog, state):
    url, key = os.getenv("PANEL_API_URL"), os.getenv("PANEL_ADMIN_KEY")
    if not (url and key):
        print("panel: PANEL_API_URL / PANEL_ADMIN_KEY not set, skipping")
        return
    dry = bot.DRY_RUN
    panel = Panel(url, key)
    ps = load_ps()
    now = time.time()
    entries = panel.list()
    print(f"panel: {len(entries)} entries in the Upcoming list")
    details = {}

    def detail(a):
        if a not in details:
            details[a] = bot.gql(bot.DETAIL_Q, {"id": a})["Media"]
            time.sleep(0.7)
        return details[a]

    def maps():
        by_a, by_m = {}, {}
        for e in entries:
            if aid(e):
                by_a[aid(e)] = e
            if mal_of(e):
                by_m[mal_of(e)] = e
        return by_a, by_m

    by_a, by_m = maps()
    deletes = [0]

    def delete_entry(e, why):
        if deletes[0] >= MAX_DELETES_PER_RUN:
            print(f"panel: delete limit reached, NOT deleting '{e.get('title')}' ({why})")
            return False
        print(f"panel: delete '{e.get('title')}' ({why})")
        if not dry:
            panel.delete(e["id"])
        deletes[0] += 1
        entries.remove(e)
        return True

    def write(e, merged, why):
        shown = ", ".join(f"{k}: '{e[k]}' -> '{v}'" if not blank(e, k) else k for k, v in sorted(merged.items()))
        print(f"panel: update '{e.get('title')}' ({why}): {shown}")
        if not dry:
            panel.update(dict(e, **merged))
        e.update(merged)

    def link(e, m):
        merged = {"anilistUrl": f"https://anilist.co/anime/{m['id']}"}
        if m.get("idMal") and blank(e, "malUrl"):
            merged["malUrl"] = f"https://myanimelist.net/anime/{m['idMal']}"
        write(e, merged, "linked to AniList")
        by_a[m["id"]] = e

    # ---- 1) LINK hand-made rows -------------------------------------------------
    if LINK_MANUAL:
        checks = 0
        for e in [x for x in entries if not aid(x) and x.get("id")]:
            if checks >= MAX_LINK_CHECKS:
                break
            if now - ps["link_checked"].get(str(e["id"]), 0) < LINK_INTERVAL:
                continue
            q = e.get("title") or e.get("alternativeTitle") or e.get("japaneseTitle")
            if not bot.title_variants(etitles(e)) or not q:
                continue
            checks += 1
            try:
                found = next((m for m in bot.gql(SEARCH_Q, {"q": q})["Page"]["media"]
                              if bot.titles_match(etitles(e), m)), None)
            except Exception as ex:
                print("panel: AniList search failed:", ex)
                continue
            time.sleep(0.7)
            ps["link_checked"][str(e["id"])] = now
            if not found:
                continue
            other = by_a.get(found["id"])
            if other is not None and other is not e:
                if found["id"] in ps["added"]:
                    # the bot created that copy earlier: keep YOUR row, remove the bot's duplicate
                    if not delete_entry(other, f"duplicate of your row '{e.get('title')}'"):
                        continue
                else:
                    print(f"panel: '{e.get('title')}' and '{other.get('title')}' are the same anime, both yours; left alone")
                    continue
            link(e, found)
        by_a, by_m = maps()

    # ---- 2) REMOVE entries whose anime is no longer "not yet released" -----------------
    ids = list(by_a)
    gone = []
    for i in range(0, len(ids), 50):
        for m in bot.gql(STATUS_Q, {"ids": ids[i:i + 50]})["Page"]["media"]:
            if m["status"] != "NOT_YET_RELEASED":
                gone.append((by_a[m["id"]], m["status"]))
    if len(gone) > MAX_DELETES_PER_RUN:
        print(f"panel: {len(gone)} removals requested (safety limit {MAX_DELETES_PER_RUN}); skipping, check manually")
        gone = []
    for e, status in gone:
        delete_entry(e, f"AniList status {status}")
    by_a, by_m = maps()

    # ---- 3) ADD popular upcoming anime that are missing -------------------------------
    cands = []
    for c in bot.gql(bot.LIST_Q, {"status": "NOT_YET_RELEASED"})["Page"]["media"]:
        k = bot.kind_of(c)
        if (c["id"] not in by_a and c["id"] not in ps["added"]
                and (c.get("popularity") or 0) >= bot.MIN_POPULARITY[k]):
            cands.append(c)
    cands.sort(key=lambda c: c["popularity"], reverse=True)

    added = 0
    for c in cands:
        if added >= MAX_ADDS_PER_RUN:
            break
        m = detail(c["id"])
        if str(m.get("idMal") or "") in by_m:
            continue
        dup = next((e for e in entries if bot.titles_match(etitles(e), m)), None)
        if dup is not None:
            print(f"panel: '{bot.main_title(m)}' already listed as '{dup.get('title')}', not adding")
            if LINK_MANUAL and not aid(dup) and dup.get("id"):
                link(dup, m)
            continue
        rec = build_record(bot, m, bot.kind_of(m))
        print(f"panel: add '{rec['title']}' ({rec['status']}, {rec['releaseDate'] or 'no date'})")
        if not dry:
            panel.add(rec)
            ps["added"].append(c["id"])
            save_ps(ps)
            time.sleep(2)
        rec["id"] = ""            # new row: real id appears on the next run
        entries.append(rec)
        by_a[c["id"]] = rec
        added += 1
    by_a, by_m = maps()

    # ---- 4) FILL blanks + SYNC dates/episodes with AniList --------------------------------
    todo = [e for e in by_a.values() if e.get("id") and str(e["id"]) not in ps["locked"]
            and now - ps["checked"].get(str(e["id"]), 0) >= FILL_INTERVAL]
    todo.sort(key=lambda e: ps["checked"].get(str(e["id"]), 0))
    for e in todo[:MAX_FILL]:
        ps["checked"][str(e["id"])] = now
        try:
            m = detail(aid(e))
            rec = build_record(bot, m, bot.kind_of(m))
        except Exception as ex:
            print(f"panel: could not fetch details for '{e.get('title')}': {ex}")
            continue
        sd = m.get("startDate") or {}
        full_date = bool(sd.get("year") and sd.get("month") and sd.get("day"))
        merged = {}
        for k in FILLABLE:                                   # blanks are always filled
            if blank(e, k) and str(rec.get(k) or "").strip():
                merged[k] = rec[k]
        for k in SYNC_OTHER + (SYNC_DATES if full_date else []):   # changed values are updated
            new = str(rec.get(k) or "").strip()
            if new and str(e.get(k) or "").strip() != new:
                merged[k] = new
        if merged:
            write(e, merged, "synced with AniList")

    # ---- 5) every row gets exactly one post -------------------------------------------
    checks = 0
    for a in list(by_a):
        if checks >= MAX_POST_CHECKS:
            break
        if str(a) in state:
            continue
        checks += 1
        try:
            m = detail(a)
            if m["status"] == "NOT_YET_RELEASED":
                bot.ensure_post(blog, state, m, bot.kind_of(m))
        except Exception as ex:
            print(f"panel: post step failed for AniList {a}: {ex}")

    # ---- 6) put the post URL into the row once the post is published ------------------
    for a, e in by_a.items():
        if not e.get("id") or not blank(e, "animeDexUrl"):
            continue
        st = state.get(str(a))
        if not st or not st.get("post_id") or st.get("deleted"):
            continue
        p = bot.POSTS_INDEX.get(st["post_id"])
        if p is None and blog and not dry:
            r = blog.get(st["post_id"])
            if r.status_code == 200:
                p = r.json()
        if p and p.get("status") == "LIVE" and p.get("url"):
            write(e, {"animeDexUrl": p["url"]}, "post is live")

    if not dry:
        save_ps(ps)
