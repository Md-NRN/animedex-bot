import requests
from . import config

def panel_request(action, **params):
    if not config.PANEL_API_URL or not config.PANEL_ADMIN_KEY:
        print("[INFO] Upcoming panel API not configured; skipping sync.")
        return None
    payload = {"action": action, "adminKey": config.PANEL_ADMIN_KEY, **params}
    r = requests.post(config.PANEL_API_URL, json=payload, timeout=30)
    r.raise_for_status()
    return r.json()
