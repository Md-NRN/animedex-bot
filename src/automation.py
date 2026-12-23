import json, re
from pathlib import Path
from . import config
from .blogger import service, list_all_posts, update_post, create_post
from .anilist import fetch_recent
from .writer import generate_article
from .thumbnail import make_thumbnail

def norm(s):
    return re.sub(r"[^a-z0-9]+"," ",(s or "").lower()).strip()

def labels_for(status, anime_format=None):
    if status == "RELEASING": return ["Anime", "Ongoing"]
    if status == "FINISHED": return ["Anime", "Completed", "Finished"]
    if anime_format == "MOVIE": return ["Anime", "Upcoming", "Theatrical"]
    return ["Anime", "Upcoming"]

def anime_status(a):
    return a.get("status") or "NOT_YET_RELEASED"

def run():
    config.validate()
    api = service()
    posts = list_all_posts(api)
    index = {}
    for p in posts:
        key = norm(p.get("title",""))
        if key: index.setdefault(key, []).append(p)
    anime_list = fetch_recent()
    Path("output/thumbnails").mkdir(parents=True,exist_ok=True)
    processed = 0
    for a in anime_list:
        titles = a.get("title") or {}
        title = titles.get("english") or titles.get("romaji") or titles.get("native") or "Untitled Anime"
        key = norm(title)
        matches = index.get(key, [])
        status = anime_status(a)
        studio_nodes = (a.get("studios") or {}).get("nodes") or []
        studio = studio_nodes[0]["name"] if studio_nodes else "TBA"
        season = f"{a.get('season') or 'TBA'} {a.get('seasonYear') or ''}".strip()
        next_ep = a.get("nextAiringEpisode")
        enriched = {
            "anilist_id": a["id"], "title": title, "titles": titles,
            "status": status, "season": season, "episodes": a.get("episodes"),
            "description": a.get("description"), "studio": studio,
            "genres": a.get("genres") or [], "site_url": a.get("siteUrl"),
            "next_episode": next_ep, "start_date": a.get("startDate"),
            "end_date": a.get("endDate")
        }
        # Existing matching post: auto-update only machine-owned episode/status region.
        if matches:
            for post in matches:
                html = post.get("content","")
                updated = update_episode_block(html, enriched)
                new_labels = labels_for(status, a.get("format"))
                if updated != html or sorted(post.get("labels",[])) != sorted(new_labels):
                    if post.get("status") == "LIVE" and config.AUTO_UPDATE_LIVE_POSTS:
                        update_post(api, post["id"], post["title"], updated, new_labels, False)
                    elif post.get("status") != "LIVE":
                        # Existing draft enrichment is opt-in and never publishes.
                        if config.AUTO_FILL_OLD_DRAFTS and has_missing_info(html):
                            article = generate_article(enriched, html)
                            update_post(api, post["id"], article["title"], article["content"], article.get("labels",new_labels), True)
            continue
        article = generate_article(enriched)
        thumb_path = f"output/thumbnails/{a['id']}.jpg"
        make_thumbnail(title, status, season, studio, thumb_path)
        # Thumbnail public URL requires GitHub Pages / external hosting setup.
        thumb_url = f"{config.THUMBNAIL_PUBLIC_BASE_URL}/{a['id']}.jpg" if config.THUMBNAIL_PUBLIC_BASE_URL else ""
        content = article["content"]
        if thumb_url:
            content = f'<div class="separator"><img src="{thumb_url}" alt="{title} anime thumbnail" width="1200" /></div>' + content
        create_post(api, article["title"], content, article.get("labels", labels_for(status, a.get("format"))))
        processed += 1
    print(f"Processed {processed} new anime candidates.")

def has_missing_info(html):
    h = (html or "").lower()
    markers = ["tba", "to be announced", "not announced"]
    return len(h) < 1800 or any(m in h for m in markers)

def update_episode_block(html, anime):
    # Safe, bounded update: only replace the explicitly marked tracker block.
    start = "<!-- ADW:EPISODE_TRACKER_START -->"
    end = "<!-- ADW:EPISODE_TRACKER_END -->"
    if start not in html or end not in html:
        return html
    ep = anime.get("next_episode") or {}
    status = anime.get("status")
    if status == "RELEASING" and ep:
        body = f'<p><b>Next episode:</b> Episode {ep.get("episode","TBA")} — schedule timestamp: {ep.get("airingAt","TBA")}.</p>'
    elif status == "FINISHED":
        total = anime.get("episodes") or "TBA"
        body = f'<p><b>Status:</b> Completed / Finished. Listed episode count: {total}.</p>'
    else:
        body = '<p><b>Status:</b> Upcoming. Release schedule has not started.</p>'
    pattern = re.escape(start) + r".*?" + re.escape(end)
    replacement = start + body + end
    return re.sub(pattern, lambda _: replacement, html, count=1, flags=re.S)
