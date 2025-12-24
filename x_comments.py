import os, time, json, sys
from typing import Dict, Iterable, List, Optional
import tweepy
import pandas as pd
from dotenv import load_dotenv

# ---------- config ----------
load_dotenv()
BEARER = os.getenv("X_BEARER_TOKEN")
if not BEARER:
    raise RuntimeError("Set X_BEARER_TOKEN in .env")

# IMPORTANT: we disable Tweepy auto-wait to avoid 3–10 minute sleeps.
client = tweepy.Client(bearer_token=BEARER, wait_on_rate_limit=False)

DATA_DIR = "data"

def ensure_dir(p: str):
    os.makedirs(p, exist_ok=True)

def jsonl_write(path: str, rows: Iterable[Dict]):
    ensure_dir(os.path.dirname(path))
    with open(path, "a", encoding="utf-8") as f:
        for r in rows:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")

def to_csv(path: str, rows: List[Dict]):
    ensure_dir(os.path.dirname(path))
    if rows:
        pd.DataFrame(rows).to_csv(path, index=False, encoding="utf-8")

def build_users_map(includes: Optional[dict]) -> Dict[str, dict]:
    m = {}
    if includes and "users" in includes:
        for u in includes["users"]:
            m[str(u["id"])] = {"username": u["username"], "name": u["name"]}
    return m

def mk_tweet_row(t: tweepy.Tweet, u_map: Dict[str, dict]) -> Dict:
    au = u_map.get(t.author_id or "", {})
    pm = t.public_metrics or {}
    return {
        "tweet_id": t.id,
        "author_id": t.author_id,
        "author_username": au.get("username"),
        "author_name": au.get("name"),
        "text": t.text,
        "created_at": str(getattr(t, "created_at", "")),
        "lang": getattr(t, "lang", None),
        "conversation_id": getattr(t, "conversation_id", None),
        "in_reply_to_user_id": getattr(t, "in_reply_to_user_id", None),
        "like_count": pm.get("like_count"),
        "reply_count": pm.get("reply_count"),
        "retweet_count": pm.get("retweet_count"),
        "quote_count": pm.get("quote_count"),
        "source": getattr(t, "source", None),
    }

def safe_request(func, *args, **kwargs):
    """
    Call a Tweepy method; if rate limited or forbidden, return None quickly.
    We avoid long sleeps to keep the run responsive.
    """
    try:
        return func(*args, **kwargs)
    except tweepy.TooManyRequests as e:
        # Hit rate limit → stop this branch
        reset = getattr(e, "reset_time", None)
        print("[rate-limit] stopping early to avoid long sleep.", file=sys.stderr)
        return None
    except tweepy.Forbidden as e:
        print("[forbidden] endpoint not available on your tier for this request.", file=sys.stderr)
        return None
    except tweepy.HTTPException as e:
        print(f"[http-error] {e}", file=sys.stderr)
        return None

# ---------- core: profile, tweets (via search), comments ----------
def get_user(username: str) -> Optional[dict]:
    resp = safe_request(
        client.get_user,
        username=username,
        user_fields=["name","username","public_metrics","created_at","description","location","verified"]
    )
    if not resp or not resp.data: return None
    u = resp.data
    pm = u.public_metrics or {}
    return {
        "id": u.id, "name": u.name, "username": u.username,
        "created_at": str(u.created_at), "description": u.description,
        "location": u.location, "verified": u.verified,
        "followers_count": pm.get("followers_count"),
        "following_count": pm.get("following_count"),
        "tweet_count": pm.get("tweet_count"),
        "listed_count": pm.get("listed_count"),
    }

def search_user_tweets(username: str, max_results: int) -> List[dict]:
    """
    Use search (from:username -is:retweet) instead of timeline endpoint.
    Works better on strict tiers and counts as user 'tweets they posted'.
    """
    rows: List[dict] = []
    next_token = None
    fetched = 0
    query = f'from:{username} -is:retweet'

    while fetched < max_results:
        resp = safe_request(
            client.search_recent_tweets,
            query=query,
            max_results=min(100, max_results - fetched),
            next_token=next_token,
            tweet_fields=["created_at","lang","public_metrics","conversation_id","in_reply_to_user_id","source"],
            expansions=["author_id"],
            user_fields=["name","username"]
        )
        if not resp or not resp.data: break
        u_map = build_users_map(resp.includes)
        for t in resp.data:
            rows.append(mk_tweet_row(t, u_map))
        fetched += len(resp.data)
        next_token = resp.meta.get("next_token")
        if not next_token: break
    return rows

def search_comments_for_tweet(tweet_id: str, max_results: int) -> List[dict]:
    """
    Comments ≈ replies to a tweet.
    Use: in_reply_to_tweet_id:ID  (recent 7 days on standard tiers)
    """
    rows: List[dict] = []
    next_token = None
    fetched = 0
    query = f"in_reply_to_tweet_id:{tweet_id}"

    while fetched < max_results:
        resp = safe_request(
            client.search_recent_tweets,
            query=query,
            max_results=min(100, max_results - fetched),
            next_token=next_token,
            tweet_fields=["created_at","lang","public_metrics","conversation_id","in_reply_to_user_id","source"],
            expansions=["author_id"],
            user_fields=["name","username"]
        )
        if not resp or not resp.data: break
        u_map = build_users_map(resp.includes)
        for t in resp.data:
            rows.append(mk_tweet_row(t, u_map))
        fetched += len(resp.data)
        next_token = resp.meta.get("next_token")
        if not next_token: break
    return rows

def get_mentions(user_id: str, limit: int) -> List[dict]:
    rows: List[dict] = []
    next_token = None
    fetched = 0
    while fetched < limit:
        resp = safe_request(
            client.get_users_mentions,
            id=user_id,
            max_results=min(100, limit - fetched),
            pagination_token=next_token,
            tweet_fields=["created_at","lang","public_metrics","conversation_id","in_reply_to_user_id","source"],
            expansions=["author_id"],
            user_fields=["name","username"]
        )
        if not resp or not resp.data: break
        u_map = build_users_map(resp.includes)
        for t in resp.data:
            rows.append(mk_tweet_row(t, u_map))
        fetched += len(resp.data)
        next_token = resp.meta.get("next_token")
        if not next_token: break
    return rows

# ---------- pipeline ----------
def run(username: str, tweets_limit: int, comments_per_tweet: int, mentions_limit: int):
    ensure_dir(DATA_DIR)

    print(f"[user] @{username}")
    user = get_user(username)
    if not user:
        print("User not found or API denied.", file=sys.stderr)
        return
    # save profile
    jsonl_write(os.path.join(DATA_DIR, f"{username}_profile.jsonl"), [user])
    to_csv(os.path.join(DATA_DIR, f"{username}_profile.csv"), [user])

    # tweets they posted (own tweets)
    print(f"[tweets] fetching up to {tweets_limit} tweets posted by @{username} …")
    tweets = search_user_tweets(username, tweets_limit)
    jsonl_write(os.path.join(DATA_DIR, f"{username}_tweets.jsonl"), tweets)
    to_csv(os.path.join(DATA_DIR, f"{username}_tweets.csv"), tweets)
    print(f"[tweets] saved: {len(tweets)}")

    # comments on those tweets
    all_comments: List[dict] = []
    if tweets:
        print(f"[comments] fetching replies for {len(tweets)} tweets (up to {comments_per_tweet} each)…")
        for i, tw in enumerate(tweets, 1):
            tid = str(tw["tweet_id"])
            print(f"  - [{i}/{len(tweets)}] tweet_id={tid}")
            comments = search_comments_for_tweet(tid, comments_per_tweet)
            all_comments.extend(comments)
    else:
        print("[comments] skipped: no tweets fetched.")

    jsonl_write(os.path.join(DATA_DIR, f"{username}_comments.jsonl"), all_comments)
    to_csv(os.path.join(DATA_DIR, f"{username}_comments.csv"), all_comments)
    print(f"[comments] saved total: {len(all_comments)}")

    # mentions (optional but useful for abuse)
    if mentions_limit > 0:
        print(f"[mentions] fetching up to {mentions_limit} …")
        mentions = get_mentions(str(user["id"]), mentions_limit)
        jsonl_write(os.path.join(DATA_DIR, f"{username}_mentions.jsonl"), mentions)
        to_csv(os.path.join(DATA_DIR, f"{username}_mentions.csv"), mentions)
        print(f"[mentions] saved: {len(mentions)}")

    print("\nDONE. Open your HTML viewer and load the username.")

if __name__ == "__main__":
    import argparse
    ap = argparse.ArgumentParser(description="Fetch a user's tweets (they posted) + comments (replies) + mentions.")
    ap.add_argument("--username", required=True, help="Screen name without @")
    ap.add_argument("--tweets-limit", type=int, default=40, help="Max user tweets to pull (via search)")
    ap.add_argument("--comments-per-tweet", type=int, default=60, help="Max replies per tweet")
    ap.add_argument("--mentions-limit", type=int, default=80, help="Max mentions to fetch")
    args = ap.parse_args()
    run(args.username, args.tweets_limit, args.comments_per_tweet, args.mentions_limit)
