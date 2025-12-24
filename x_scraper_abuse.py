import os
import time
import json
from typing import Dict, Iterable, List, Optional

import tweepy
import pandas as pd
from dotenv import load_dotenv

load_dotenv()

BEARER_TOKEN = os.getenv("X_BEARER_TOKEN")
if not BEARER_TOKEN:
    raise RuntimeError("Missing X_BEARER_TOKEN in .env")

client = tweepy.Client(bearer_token=BEARER_TOKEN, wait_on_rate_limit=True)

def ensure_dir(path: str) -> None:
    os.makedirs(os.path.dirname(path), exist_ok=True)

def jsonl_write(path: str, rows: Iterable[Dict]) -> None:
    ensure_dir(path)
    with open(path, "a", encoding="utf-8") as f:
        for r in rows:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")

def build_users_map(includes: Optional[dict]) -> Dict[str, dict]:
    u_map = {}
    if includes and "users" in includes:
        for u in includes["users"]:
            u_map[str(u["id"])] = {"username": u.username, "name": u.name}
    return u_map

def make_tweet_row(t: tweepy.Tweet, users_map: Dict[str, dict]) -> Dict:
    author = users_map.get(t.author_id, {})
    return {
        "tweet_id": t.id,
        "author_id": t.author_id,
        "author_username": author.get("username"),
        "text": t.text,
        "created_at": str(getattr(t, "created_at", "")),
        "conversation_id": getattr(t, "conversation_id", None),
        "metrics": t.public_metrics,
    }

def get_replies_for_user(user_id: str, max_results: int = 200) -> List[dict]:
    rows = []
    token = None
    fetched = 0
    query = f"in_reply_to_user_id:{user_id}"

    while fetched < max_results:
        resp = client.search_recent_tweets(
            query=query,
            max_results=min(100, max_results - fetched),
            next_token=token,
            tweet_fields=["created_at", "public_metrics", "conversation_id"],
            expansions=["author_id"],
            user_fields=["username", "name"]
        )
        if not resp.data:
            break
        users_map = build_users_map(resp.includes)
        for t in resp.data:
            rows.append(make_tweet_row(t, users_map))
        fetched += len(resp.data)
        token = resp.meta.get("next_token")
        if not token:
            break
    return rows

def search_abusive(keywords: List[str], max_results: int = 500) -> List[dict]:
    rows = []
    token = None
    fetched = 0
    query = "(" + " OR ".join(f'"{k}"' for k in keywords) + ") lang:en -is:retweet -is:quote"

    while fetched < max_results:
        resp = client.search_recent_tweets(
            query=query,
            max_results=min(100, max_results - fetched),
            next_token=token,
            tweet_fields=["created_at", "public_metrics", "conversation_id"],
            expansions=["author_id"],
            user_fields=["username", "name"]
        )
        if not resp.data:
            break
        users_map = build_users_map(resp.includes)
        for t in resp.data:
            rows.append(make_tweet_row(t, users_map))
        fetched += len(resp.data)
        token = resp.meta.get("next_token")
        if not token:
            break
    return rows

if __name__ == "__main__":
    import argparse

    ap = argparse.ArgumentParser(description="Collect replies and abusive tweets for modeling")
    ap.add_argument("--username", help="Collect replies to this user (without @)")
    ap.add_argument("--keywords", nargs="+", help="List of abusive keywords to search for")
    ap.add_argument("--limit", type=int, default=500, help="Max results per task")
    args = ap.parse_args()

    if args.username:
        resp = client.get_user(username=args.username)
        if not resp.data:
            print("User not found.")
        else:
            uid = resp.data.id
            print(f"Fetching up to {args.limit} replies to @{args.username} ...")
            replies = get_replies_for_user(str(uid), max_results=args.limit)
            jsonl_write(f"data/{args.username}_replies_abuse.jsonl", replies)
            print(f"Saved {len(replies)} replies.")

    if args.keywords:
        print(f"Searching abusive tweets with keywords: {args.keywords}")
        abusive = search_abusive(args.keywords, max_results=args.limit)
        jsonl_write(f"data/abusive_search.jsonl", abusive)
        print(f"Saved {len(abusive)} abusive tweets.")
