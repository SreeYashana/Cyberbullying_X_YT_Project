import os
from urllib.parse import urlparse, parse_qs

import tweepy
from dotenv import load_dotenv

load_dotenv()

CLIENT_ID = os.getenv("X_CLIENT_ID")
CLIENT_SECRET = os.getenv("X_CLIENT_SECRET")  # may be optional for PKCE
REDIRECT_URI = "http://127.0.0.1:8080/callback"  # must match your app setting exactly
SCOPES = ["tweet.read", "users.read", "follows.read", "offline.access"]  # adjust as needed

if not CLIENT_ID:
    raise RuntimeError("Missing X_CLIENT_ID in .env")

# Build OAuth2 handler (PKCE)
oauth2_user_handler = tweepy.OAuth2UserHandler(
    client_id=CLIENT_ID,
    redirect_uri=REDIRECT_URI,
    scope=SCOPES,
    client_secret=CLIENT_SECRET,  # can be None if using pure PKCE and app is set accordingly
)

auth_url = oauth2_user_handler.get_authorization_url()
print("\nOpen this URL in your browser and authorize the app:\n")
print(auth_url)
print("\nAfter login, you will be redirected to a URL like:")
print("http://127.0.0.1:8080/callback?code=XXXXX&state=YYYYY\n")
redirected = input("Paste the FULL redirected URL here and press Enter:\n> ").strip()

# Extract 'code' param
parsed = urlparse(redirected)
code = parse_qs(parsed.query).get("code")
if not code:
    raise RuntimeError("No 'code' query parameter found in the pasted URL.")
code = code[0]

# Exchange code for token
token = oauth2_user_handler.fetch_token(code=code)
access_token = token.get("access_token")
refresh_token = token.get("refresh_token")

print("\nSUCCESS!")
print("X_USER_ACCESS_TOKEN =", access_token)
if refresh_token:
    print("REFRESH_TOKEN (optional to store) =", refresh_token)
print("\nAdd X_USER_ACCESS_TOKEN to your .env and re-run the scraper with --include-network.")
