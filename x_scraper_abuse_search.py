import os
import pandas as pd
import tweepy
from dotenv import load_dotenv

load_dotenv()

BEARER_TOKEN = os.getenv("X_BEARER_TOKEN")
if not BEARER_TOKEN:
    raise RuntimeError("Missing X_BEARER_TOKEN")

client = tweepy.Client(bearer_token=BEARER_TOKEN, wait_on_rate_limit=True)

BAD_WORDS = [
    "fuck","shit","asshole","bitch","damn",
    "idiot","moron","hate","kill","die","stupid"
]

def fetch_bad_tweets(username, limit=100):
    query = "(" + " OR ".join(f'"{w}"' for w in BAD_WORDS) + f") from:{username} -is:retweet lang:en"
    rows = []
    token = None
    fetched = 0

    while fetched < limit:
        resp = client.search_recent_tweets(
            query=query,
            max_results=min(100, limit - fetched),
            next_token=token,
            tweet_fields=["created_at","public_metrics"]
        )
        if not resp.data:
            break

        for t in resp.data:
            rows.append({
                "tweet_id": t.id,
                "text": t.text,
                "created_at": str(t.created_at),
                "like_count": t.public_metrics["like_count"],
                "retweet_count": t.public_metrics["retweet_count"],
                "reply_count": t.public_metrics["reply_count"],
                "quote_count": t.public_metrics["quote_count"]
            })

        fetched += len(resp.data)
        token = resp.meta.get("next_token")
        if not token:
            break

    return rows

if __name__ == "__main__":
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("--username", required=True)
    ap.add_argument("--limit", type=int, default=100)
    args = ap.parse_args()

    os.makedirs("data", exist_ok=True)
    rows = fetch_bad_tweets(args.username, args.limit)

    out = f"data/{args.username}_tweets.csv"
    pd.DataFrame(rows).to_csv(out, index=False, encoding="utf-8")

    print(f"✅ Saved {len(rows)} abusive tweets to {out}")
