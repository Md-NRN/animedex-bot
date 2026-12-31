
import os
from dotenv import load_dotenv

load_dotenv()


def get(name, default=""):
    return os.getenv(name, default).strip()


G_CLIENT_ID = get("G_CLIENT_ID")
G_CLIENT_SECRET = get("G_CLIENT_SECRET")
G_REFRESH_TOKEN = get("G_REFRESH_TOKEN")
GEMINI_API_KEY = get("GEMINI_API_KEY")
TMDB_API_KEY = get("TMDB_API_KEY")
BLOG_ID = get("BLOG_ID")

PANEL_API_URL = get("PANEL_API_URL")
PANEL_ADMIN_KEY = get("PANEL_ADMIN_KEY")

CLOUDINARY_CLOUD_NAME = get("CLOUDINARY_CLOUD_NAME")
CLOUDINARY_UPLOAD_PRESET = get("CLOUDINARY_UPLOAD_PRESET")

ANILIST_API_URL = get(
    "ANILIST_API_URL",
    "https://graphql.anilist.co"
)

GEMINI_MODEL = get("GEMINI_MODEL", "gemini-3.8-flash")

DRY_RUN = get("DRY_RUN", "true").lower() == "true"

AUTO_UPDATE_LIVE_POSTS = (
    get("AUTO_UPDATE_LIVE_POSTS", "false").lower() == "true"
)

AUTO_FILL_OLD_DRAFTS = (
    get("AUTO_FILL_OLD_DRAFTS", "true").lower() == "true"
)

MAX_DRAFTS_PER_RUN = int(get("MAX_DRAFTS_PER_RUN", "5"))
MAX_DRAFT_UPDATES_PER_RUN = int(
    get("MAX_DRAFT_UPDATES_PER_RUN", "1")
)
MAX_UPCOMING_CHANGES_PER_RUN = int(
    get("MAX_UPCOMING_CHANGES_PER_RUN", "20")
)
MAX_UPCOMING_UPDATES_PER_RUN = int(
    get("MAX_UPCOMING_UPDATES_PER_RUN", "100")
)

# Conservative rolling 24-hour Gemini request cap.
MAX_GEMINI_REQUESTS_24H = int(
    get("MAX_GEMINI_REQUESTS_24H", "15")
)

STATE_FILE = get(
    "STATE_FILE",
    "state/automation_state.json"
)


def validate():
    missing = [
        key
        for key, value in {
            "G_CLIENT_ID": G_CLIENT_ID,
            "G_CLIENT_SECRET": G_CLIENT_SECRET,
            "G_REFRESH_TOKEN": G_REFRESH_TOKEN,
            "GEMINI_API_KEY": GEMINI_API_KEY,
            "BLOG_ID": BLOG_ID,
        }.items()
        if not value
    ]

    if missing:
        raise RuntimeError(
            "Missing required environment variables: "
            + ", ".join(missing)
        )

    if MAX_GEMINI_REQUESTS_24H < 1:
        raise RuntimeError(
            "MAX_GEMINI_REQUESTS_24H must be at least 1."
        )
    if MAX_DRAFT_UPDATES_PER_RUN < 1:
        raise RuntimeError(
            "MAX_DRAFT_UPDATES_PER_RUN must be at least 1."
        )
    if MAX_UPCOMING_CHANGES_PER_RUN < 1:
        raise RuntimeError(
            "MAX_UPCOMING_CHANGES_PER_RUN must be at least 1."
        )
    if MAX_UPCOMING_UPDATES_PER_RUN < 1:
        raise RuntimeError(
            "MAX_UPCOMING_UPDATES_PER_RUN must be at least 1."
        )
