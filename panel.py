"""Keeps the "Upcoming Anime" admin panel (Google Apps Script API) in sync with AniList.

- ADD:    popular NOT_YET_RELEASED anime that are not in the panel yet
- REMOVE: panel entries (that have an AniList URL) whose anime started airing / finished
- LINK:   fills "AnimeDex Post URL" once the matching blog post is published

Needs two GitHub secrets: PANEL_API_URL and PANEL_ADMIN_KEY. Without them this step is skipped.
Entries WITHOUT an AniList URL are never touched. Anime you delete by hand are never re-added.
"""
import json
import os
import re
import time
from pathlib import Path

import requests

PANEL_STATE = Path("panel_state.json")
MAX_ADDS_PER_RUN = int(os.getenv("PANEL_MAX_ADDS", "10"))
MAX_DELETES_PER_RUN = 15  # safety brake against a bad API answer
MAX_LINK_CHECKS = 15
ANILIST_ID_RE = re.compile(r"anilist\.co/anime/(\d+)")
MONTHS = ["January", "February", "March", "April", "May", "June", "July",
          "August", "September", "October", "November", "December"]
FORMAT_MAP = {"TV": "TV", "TV_SHORT": "TV", "MOVIE": "Movie", "OVA": "OVA", "ONA": "ONA", "SPECIAL": "Special"}
STATUS_Q = """
query ($ids: [Int]) {
  Page(page: 1, perPage: 50) { media(id_in: $ids, type: ANIME) { id status } }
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


def norm(s):
    return re.sub(r"[^a-z0-9]+", "", str(s or "").lower())


def build_record(bot, m, kind):
    sd = m.get("startDate") or {}
    t = m["title"]
    title = bot.main_title(m)
    tr = m.get("trailer") or {}
    trailer = f"https://www.youtube.com/watch?v={tr['id']}" if tr.get("site") == "youtube" and tr.get("id") else ""
    official = next((l["url"] for l in (m.get("externalLinks") or []) if l.get("site") == "Official Site"), "")
    return {
        "title": title,
        "japaneseTitle": t.get("native") or "",
        "alternativeTitle": t["romaji"] if t.get("romaji") and t["romaji"] != title else "",
        "poster": (m.get("coverImage") or {}).get("extraLarge") or "",
        "banner": m.get("bannerImage") or "",
        "releaseDate": bot.fmt_date(sd) or "",
        "releaseMonth": MONTHS[sd["month"] - 1] if sd.get("month") else "",
        "releaseYear": str(sd["year"]) if sd.get("year") else "",
        "releaseSeason": (m.get("season") or "").title(),
        "format": FORMAT_MAP.get(m.get("format"), "TV"),
        "genres": ", ".join(m.get("genres") or []),
        "studio": bot.studio_of(m) or "",
        "source": (m.get("source") or "").replace("_", " ").title(),
        "episodes": str(m["episodes"]) if m.get("episodes") else "",
        "duration": f"{m['duration']} min" if m.get("duration") else "",
        "ageRating": "",
        "status": "Upcoming" if kind == "upcoming" else "Announced",
        "animeDexUrl": "",
        "officialUrl": official,
        "trailerUrl": trailer,
        "malUrl": f"https://myanimelist.net/anime/{m['idMal']}" if m.get("idMal") else "",
        "anilistUrl": f"https://anilist.co/anime/{m['id']}",
        "displayOrder": 0,
        "featured": False,
    }


def load_ps():
    return json.loads(PANEL_STATE.read_text()) if PANEL_STATE.exists() else {"added": []}


def save_ps(ps):
    PANEL_STATE.write_text(json.dumps(ps, indent=2) + "\n")


def sync(bot, blog, state):
    url, key = os.getenv("PANEL_API_URL"), os.getenv("PANEL_ADMIN_KEY")
    if not (url and key):
        print("panel: PANEL_API_URL / PANEL_ADMIN_KEY not set, skipping")
        return
    panel = Panel(url, key)
    ps = load_ps()
    entries = panel.list()
    print(f"panel: {len(entries)} entries in the Upcoming list")

    by_anilist = {}
    for e in entries:
        mt = ANILIST_ID_RE.search(str(e.get("anilistUrl") or ""))
        if mt:
            by_anilist[int(mt.group(1))] = e

    # 1) REMOVE entries whose anime is no longer "not yet released"
    to_remove = []
    ids = list(by_anilist)
    for i in range(0, len(ids), 50):
        for m in bot.gql(STATUS_Q, {"ids": ids[i:i + 50]})["Page"]["media"]:
            if m["status"] != "NOT_YET_RELEASED":
                to_remove.append((by_anilist[m["id"]], m["status"]))
    if len(to_remove) > MAX_DELETES_PER_RUN:
        print(f"panel: {len(to_remove)} removals requested, more than the safety limit "
              f"({MAX_DELETES_PER_RUN}). Skipping removals, please check manually.")
        to_remove = []
    for e, status in to_remove:
        print(f"panel: remove '{e.get('title')}' (AniList status {status})")
        if not bot.DRY_RUN:
            panel.delete(e["id"])
            by_anilist.pop(int(ANILIST_ID_RE.search(e["anilistUrl"]).group(1)), None)

    # 2) ADD popular upcoming anime that are missing
    titles_in_panel = {norm(e.get("title")) for e in entries}
    cands = []
    for c in bot.gql(bot.LIST_Q, {"status": "NOT_YET_RELEASED"})["Page"]["media"]:
        k = bot.kind_of(c)
        if (c["id"] not in by_anilist and c["id"] not in ps["added"]
                and (c.get("popularity") or 0) >= bot.MIN_POPULARITY[k]):
            cands.append(c)
    cands.sort(key=lambda c: c["popularity"], reverse=True)

    added = 0
    for c in cands:
        if added >= MAX_ADDS_PER_RUN:
            break
        m = bot.gql(bot.DETAIL_Q, {"id": c["id"]})["Media"]
        rec = build_record(bot, m, bot.kind_of(m))
        if norm(rec["title"]) in titles_in_panel:  # you already added it by hand
            ps["added"].append(c["id"])
            continue
        print(f"panel: add '{rec['title']}' ({rec['status']}, {rec['releaseDate'] or 'no date'})")
        if not bot.DRY_RUN:
            panel.add(rec)
            ps["added"].append(c["id"])
            save_ps(ps)
            time.sleep(2)
        added += 1
    if not bot.DRY_RUN:
        save_ps(ps)

    # 3) LINK: fill "AnimeDex Post URL" when the matching post is published
    if blog and not bot.DRY_RUN:
        checked = 0
        for aid, e in by_anilist.items():
            if e.get("animeDexUrl") or checked >= MAX_LINK_CHECKS:
                continue
            st = state.get(str(aid))
            if not st or not st.get("post_id") or st.get("deleted"):
                continue
            checked += 1
            r = blog.get(st["post_id"])
            if r.status_code != 200:
                continue
            post = r.json()
            if post.get("status") == "LIVE" and post.get("url"):
                print(f"panel: link '{e.get('title')}' -> {post['url']}")
                panel.update(dict(e, animeDexUrl=post["url"]))
