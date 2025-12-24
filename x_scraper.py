import os
import time
import json
from typing import Dict, Iterable, List, Optional

import tweepy
import pandas as pd
from dotenv import load_dotenv

# -----------------------------------
# Config / Client
# -----------------------------------
load_dotenv()

BEARER_TOKEN = os.getenv("X_BEARER_TOKEN")
CLIENT_ID = os.getenv("X_CLIENT_ID")
CLIENT_SECRET = os.getenv("X_CLIENT_SECRET")
USER_ACCESS_TOKEN = os.getenv("X_USER_ACCESS_TOKEN")  # OAuth2 user-context (optional)

if not BEARER_TOKEN:
    raise RuntimeError("Missing X_BEARER_TOKEN in .env")

# Build client. If USER_ACCESS_TOKEN exists, Tweepy uses it for user-context calls.
client = tweepy.Client(
    bearer_token=BEARER_TOKEN,
    access_token=USER_ACCESS_TOKEN,   # safe if None
    wait_on_rate_limit=True
)

# -----------------------------------
# IO helpers
# -----------------------------------
def ensure_dir(path: str) -> None:
    os.makedirs(os.path.dirname(path), exist_ok=True)

def jsonl_write(path: str, rows: Iterable[Dict]) -> None:
    ensure_dir(path)
    with open(path, "a", encoding="utf-8") as f:
        for r in rows:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")

def to_csv(path: str, rows: List[Dict]) -> None:
    ensure_dir(path)
    if not rows:
        return
    pd.DataFrame(rows).to_csv(path, index=False, encoding="utf-8")

def safe_get(obj, path: List[str], default=None):
    cur = obj
    for p in path:
        if isinstance(cur, dict) and p in cur:
            cur = cur[p]
        else:
            return default
    return cur

def build_users_map(includes: Optional[dict]) -> Dict[str, dict]:
    u_map = {}
    if includes and "users" in includes:
        for u in includes["users"]:
            u_map[str(u["id"])] = u
    return u_map

def make_tweet_row(t: tweepy.Tweet, users_map: Dict[str, dict]) -> Dict:
    author = users_map.get(t.author_id, {})
    return {
        "tweet_id": t.id,
        "author_id": t.author_id,
        "author_username": author.get("username"),
        "author_name": author.get("name"),
        "text": t.text,
        "created_at": str(getattr(t, "created_at", "")),
        "lang": getattr(t, "lang", None),
        "like_count": (t.public_metrics or {}).get("like_count"),
        "retweet_count": (t.public_metrics or {}).get("retweet_count"),
        "reply_count": (t.public_metrics or {}).get("reply_count"),
        "quote_count": (t.public_metrics or {}).get("quote_count"),
        "conversation_id": getattr(t, "conversation_id", None),
        "in_reply_to_user_id": getattr(t, "in_reply_to_user_id", None),
        "possibly_sensitive": getattr(t, "possibly_sensitive", None),
        "source": getattr(t, "source", None),
    }

def rate_limit_pause(seconds: int = 60):
    print(f"[rate-limit] sleeping {seconds}s …")
    time.sleep(seconds)

# -----------------------------------
# Fetchers
# -----------------------------------
def get_user_by_username(username: str) -> Optional[dict]:
    try:
        resp = client.get_user(
            username=username,
            user_fields=[
                "name", "username", "public_metrics",
                "created_at", "description", "location", "verified"
            ]
        )
    except tweepy.TooManyRequests:
        rate_limit_pause()
        return get_user_by_username(username)

    if resp.data:
        u = resp.data
        return {
            "id": u.id,
            "name": u.name,
            "username": u.username,
            "created_at": str(u.created_at),
            "description": u.description,
            "location": u.location,
            "verified": u.verified,
            "followers_count": safe_get(u.public_metrics, ["followers_count"]),
            "following_count": safe_get(u.public_metrics, ["following_count"]),
            "tweet_count": safe_get(u.public_metrics, ["tweet_count"]),
            "listed_count": safe_get(u.public_metrics, ["listed_count"]),
        }
    return None

def get_user_tweets(user_id: str, max_results: int = 1000) -> List[dict]:
    all_rows: List[dict] = []
    token = None
    fetched = 0

    while fetched < max_results:
        try:
            resp = client.get_users_tweets(
                id=user_id,
                max_results=min(100, max_results - fetched),
                pagination_token=token,
                tweet_fields=[
                    "created_at", "lang", "public_metrics", "conversation_id",
                    "in_reply_to_user_id", "possibly_sensitive", "source"
                ],
                expansions=["author_id"],
                user_fields=["name", "username"]
            )
        except tweepy.TooManyRequests:
            rate_limit_pause()
            continue

        if not resp.data:
            break

        users_map = build_users_map(resp.includes)
        for t in resp.data:
            all_rows.append(make_tweet_row(t, users_map))
        fetched += len(resp.data)
        token = resp.meta.get("next_token")
        if not token:
            break
    return all_rows

def get_replies_for_tweet(tweet_id: str, max_results: int = 500) -> List[dict]:
    # Uses recent search: in_reply_to_tweet_id:ID
    all_rows: List[dict] = []
    token = None
    fetched = 0
    query = f"in_reply_to_tweet_id:{tweet_id}"

    while fetched < max_results:
        try:
            resp = client.search_recent_tweets(
                query=query,
                max_results=min(100, max_results - fetched),
                next_token=token,
                tweet_fields=[
                    "created_at", "lang", "public_metrics", "conversation_id",
                    "in_reply_to_user_id", "possibly_sensitive", "source"
                ],
                expansions=["author_id"],
                user_fields=["name", "username"]
            )
        except tweepy.TooManyRequests:
            rate_limit_pause()
            continue

        if not resp.data:
            break

        users_map = build_users_map(resp.includes)
        for t in resp.data:
            all_rows.append(make_tweet_row(t, users_map))
        fetched += len(resp.data)
        token = resp.meta.get("next_token")
        if not token:
            break
    return all_rows

def get_mentions(user_id: str, max_results: int = 500) -> List[dict]:
    all_rows: List[dict] = []
    token = None
    fetched = 0

    while fetched < max_results:
        try:
            resp = client.get_users_mentions(
                id=user_id,
                max_results=min(100, max_results - fetched),
                pagination_token=token,
                tweet_fields=[
                    "created_at", "lang", "public_metrics", "conversation_id",
                    "in_reply_to_user_id", "possibly_sensitive", "source"
                ],
                expansions=["author_id"],
                user_fields=["name", "username"]
            )
        except tweepy.TooManyRequests:
            rate_limit_pause()
            continue

        if not resp.data:
            break

        users_map = build_users_map(resp.includes)
        for t in resp.data:
            all_rows.append(make_tweet_row(t, users_map))
        fetched += len(resp.data)
        token = resp.meta.get("next_token")
        if not token:
            break
    return all_rows

def search_recent(query: str, max_results: int = 500) -> List[dict]:
    all_rows: List[dict] = []
    token = None
    fetched = 0

    while fetched < max_results:
        try:
            resp = client.search_recent_tweets(
                query=query,
                max_results=min(100, max_results - fetched),
                next_token=token,
                tweet_fields=[
                    "created_at", "lang", "public_metrics", "conversation_id",
                    "in_reply_to_user_id", "possibly_sensitive", "source"
                ],
                expansions=["author_id"],
                user_fields=["name", "username"]
            )
        except tweepy.TooManyRequests:
            rate_limit_pause()
            continue

        if not resp.data:
            break

        users_map = build_users_map(resp.includes)
        for t in resp.data:
            all_rows.append(make_tweet_row(t, users_map))
        fetched += len(resp.data)
        token = resp.meta.get("next_token")
        if not token:
            break
    return all_rows

def get_followers(user_id: str, max_results: int = 1000) -> List[dict]:
    all_rows: List[dict] = []
    token = None
    fetched = 0

    while fetched < max_results:
        try:
            resp = client.get_users_followers(
                id=user_id,
                max_results=min(1000, max_results - fetched),
                pagination_token=token,
                user_fields=["name", "username", "created_at", "public_metrics", "verified"]
            )
        except tweepy.Forbidden:
            # Happens on bearer-only / unsupported tier / missing user-context
            raise
        except tweepy.TooManyRequests:
            rate_limit_pause()
            continue

        if not resp.data:
            break

        for u in resp.data:
            all_rows.append({
                "id": u.id,
                "name": u.name,
                "username": u.username,
                "created_at": str(getattr(u, "created_at", "")),
                "verified": getattr(u, "verified", None),
                "followers_count": safe_get(getattr(u, "public_metrics", {}) or {}, ["followers_count"]),
                "following_count": safe_get(getattr(u, "public_metrics", {}) or {}, ["following_count"]),
                "tweet_count": safe_get(getattr(u, "public_metrics", {}) or {}, ["tweet_count"]),
                "listed_count": safe_get(getattr(u, "public_metrics", {}) or {}, ["listed_count"]),
            })
        fetched += len(resp.data)
        token = resp.meta.get("next_token")
        if not token:
            break
    return all_rows

def get_following(user_id: str, max_results: int = 1000) -> List[dict]:
    all_rows: List[dict] = []
    token = None
    fetched = 0

    while fetched < max_results:
        try:
            resp = client.get_users_following(
                id=user_id,
                max_results=min(1000, max_results - fetched),
                pagination_token=token,
                user_fields=["name", "username", "created_at", "public_metrics", "verified"]
            )
        except tweepy.Forbidden:
            raise
        except tweepy.TooManyRequests:
            rate_limit_pause()
            continue

        if not resp.data:
            break

        for u in resp.data:
            all_rows.append({
                "id": u.id,
                "name": u.name,
                "username": u.username,
                "created_at": str(getattr(u, "created_at", "")),
                "verified": getattr(u, "verified", None),
                "followers_count": safe_get(getattr(u, "public_metrics", {}) or {}, ["followers_count"]),
                "following_count": safe_get(getattr(u, "public_metrics", {}) or {}, ["following_count"]),
                "tweet_count": safe_get(getattr(u, "public_metrics", {}) or {}, ["tweet_count"]),
                "listed_count": safe_get(getattr(u, "public_metrics", {}) or {}, ["listed_count"]),
            })
        fetched += len(resp.data)
        token = resp.meta.get("next_token")
        if not token:
            break
    return all_rows

# -----------------------------------
# Orchestrations
# -----------------------------------
def dump_user_bundle(username: str, tweets_limit=200, replies_per_tweet=200, include_network=False) -> None:
    print(f"[user] resolving @{username} …")
    user = get_user_by_username(username)
    if not user:
        print("User not found.")
        return

    uid = str(user["id"])
    print(f"[user] {user}")

    # Save profile
    jsonl_write(f"data/{username}_profile.jsonl", [user])
    to_csv(f"data/{username}_profile.csv", [user])

    # ---- SMART SKIP: if no tweets, don't call the timeline (saves rate limit)
    if (user.get("tweet_count") or 0) == 0:
        print("[tweets] skipped: user has 0 tweets")
        tweets = []
    else:
        # keep limits modest to avoid hitting rate limits
        tweets_limit = min(tweets_limit, 50)
        print(f"[tweets] fetching up to {tweets_limit} tweets …")
        tweets = get_user_tweets(uid, max_results=tweets_limit)

    jsonl_write(f"data/{username}_tweets.jsonl", tweets)
    to_csv(f"data/{username}_tweets.csv", tweets)
    print(f"[tweets] saved: {len(tweets)}")

    # Replies only make sense if there are tweets
    all_replies: List[dict] = []
    if tweets:
        replies_per_tweet = min(replies_per_tweet, 50)
        for i, tw in enumerate(tweets, 1):
            tid = str(tw["tweet_id"])
            print(f"[replies] {i}/{len(tweets)} tweet_id={tid} …")
            reps = get_replies_for_tweet(tid, max_results=replies_per_tweet)
            all_replies.extend(reps)
    else:
        print("[replies] skipped: no tweets")

    jsonl_write(f"data/{username}_replies.jsonl", all_replies)
    to_csv(f"data/{username}_replies.csv", all_replies)
    print(f"[replies] saved total: {len(all_replies)}")

    # Mentions (cheap and useful)
    print("[mentions] fetching up to 100 mentions …")
    mentions = get_mentions(uid, max_results=100)
    jsonl_write(f"data/{username}_mentions.jsonl", mentions)
    to_csv(f"data/{username}_mentions.csv", mentions)
    print(f"[mentions] saved: {len(mentions)}")

    # Followers / Following (optional)
    if include_network:
        try:
            print("[followers] fetching up to 300 followers …")
            followers = get_followers(uid, max_results=300)
            jsonl_write(f"data/{username}_followers.jsonl", followers)
            to_csv(f"data/{username}_followers.csv", followers)
            print(f"[followers] saved: {len(followers)}")
        except tweepy.Forbidden:
            print("[followers] skipped: 403 Forbidden (requires user-context OAuth or higher tier).")

        try:
            print("[following] fetching up to 300 following …")
            following = get_following(uid, max_results=300)
            jsonl_write(f"data/{username}_following.jsonl", following)
            to_csv(f"data/{username}_following.csv", following)
            print(f"[following] saved: {len(following)}")
        except tweepy.Forbidden:
            print("[following] skipped: 403 Forbidden (requires user-context OAuth or higher tier).")
    else:
        print("[network] skipped (use --include-network)")

def dump_search(query: str, limit=500) -> None:
    print(f"[search] '{query}' up to {limit} …")
    rows = search_recent(query, max_results=limit)
    safe_q = "".join(c for c in query if c.isalnum() or c in ("_", "-")).strip()
    if not safe_q:
        safe_q = "query"
    jsonl_write(f"data/search_{safe_q}.jsonl", rows)
    to_csv(f"data/search_{safe_q}.csv", rows)
    print(f"[search] saved: {len(rows)}")

# -----------------------------------
# CLI
# -----------------------------------
if __name__ == "__main__":
    import argparse

    ap = argparse.ArgumentParser(description="X (Twitter) read-only scraper using v2 API")
    sub = ap.add_subparsers(dest="cmd", required=True)

    p1 = sub.add_parser("user", help="Fetch a user's bundle: profile, tweets, replies, mentions, (optionally) followers/following")
    p1.add_argument("--username", required=True, help="Screen name without @")
    p1.add_argument("--tweets-limit", type=int, default=200, help="Max tweets from user timeline")
    p1.add_argument("--replies-per-tweet", type=int, default=200, help="Max replies per tweet")
    p1.add_argument("--include-network", action="store_true", help="Also fetch followers/following (requires OAuth2 user token or eligible tier)")

    p2 = sub.add_parser("search", help="Search recent tweets by keyword")
    p2.add_argument("--query", required=True, help='E.g. "(genai OR llm) lang:en -is:retweet"')
    p2.add_argument("--limit", type=int, default=500)

    args = ap.parse_args()

    if args.cmd == "user":
        dump_user_bundle(
            username=args.username,
            tweets_limit=args.tweets_limit,
            replies_per_tweet=args.replies_per_tweet,
            include_network=args.include_network,
        )
    elif args.cmd == "search":
        dump_search(args.query, args.limit)
