"""Run ONCE on your own PC to get a Blogger refresh token.

1. Put the OAuth client file (Desktop app) next to this script as client_secret.json
2. pip install google-auth-oauthlib
3. python get_token.py  -> browser opens -> log in with the Google account that owns the blog
4. Copy the three printed values into GitHub Secrets.
"""
import json

from google_auth_oauthlib.flow import InstalledAppFlow

SCOPES = ["https://www.googleapis.com/auth/blogger"]

flow = InstalledAppFlow.from_client_secrets_file("client_secret.json", SCOPES)
creds = flow.run_local_server(port=0, access_type="offline", prompt="consent")

with open("client_secret.json") as f:
    cfg = json.load(f)
cfg = cfg.get("installed") or cfg.get("web")

print("\n=== Add these as GitHub repository secrets ===")
print("G_CLIENT_ID     =", cfg["client_id"])
print("G_CLIENT_SECRET =", cfg["client_secret"])
print("G_REFRESH_TOKEN =", creds.refresh_token)
print("\nKeep these private. Never commit client_secret.json.")
