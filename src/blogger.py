from google.oauth2.credentials import Credentials
from google.auth.transport.requests import Request
from googleapiclient.discovery import build
from . import config

def service():
    creds = Credentials(
        token=None,
        refresh_token=config.G_REFRESH_TOKEN,
        token_uri="https://oauth2.googleapis.com/token",
        client_id=config.G_CLIENT_ID,
        client_secret=config.G_CLIENT_SECRET,
        scopes=["https://www.googleapis.com/auth/blogger"],
    )
    creds.refresh(Request())
    return build("blogger", "v3", credentials=creds, cache_discovery=False)

def list_all_posts(api, status=None):
    out, page = [], None
    while True:
        args = {"blogId": config.BLOG_ID, "maxResults": 500, "fetchBodies": True}
        if status:
            args["status"] = [status]
        if page:
            args["pageToken"] = page
        data = api.posts().list(**args).execute()
        out.extend(data.get("items", []))
        page = data.get("nextPageToken")
        if not page:
            return out

def update_post(api, post_id, title, content, labels, is_draft):
    if config.DRY_RUN:
        print(f"[DRY RUN] Would update post {post_id}: {title}")
        return None
    body = {"title": title, "content": content, "labels": labels}
    return api.posts().update(
        blogId=config.BLOG_ID, postId=post_id, body=body
    ).execute()

def create_post(api, title, content, labels):
    if config.DRY_RUN:
        print(f"[DRY RUN] Would create draft: {title}")
        return None
    return api.posts().insert(
        blogId=config.BLOG_ID,
        body={"title": title, "content": content, "labels": labels},
        isDraft=True,
    ).execute()
