import os, sys, json, math, time
from typing import List, Dict, Iterable, Optional, Tuple
import tweepy
import pandas as pd
from dotenv import load_dotenv

# ----------------- Setup -----------------
load_dotenv()
BEARER = os.getenv("X_BEARER_TOKEN")
if not BEARER:
    raise RuntimeError("Missing X_BEARER_TOKEN in .env")

# Turn OFF auto-wait to avoid very long sleeps on strict tiers.
client = tweepy.Client(bearer_token=BEARER, wait_on_rate_limit=False)
DATA_DIR = "data"

def ensure_dir(path: str):
    os.makedirs(path, exist_ok=True)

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

def mk_row(t: tweepy.Tweet, u_map: Dict[str, dict]) -> Dict:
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

# ----------------- Query builder -----------------
def read_keywords(keywords: List[str], keywords_file: Optional[str]) -> List[str]:
    ks = [k.strip() for k in keywords if k.strip()]
    if keywords_file:
        with open(keywords_file, "r", encoding="utf-8") as f:
            for line in f:
                w = line.strip()
                if w and not w.startswith("#"):
                    ks.append(w)
    # dedup, keep order
    seen, dedup = set(), []
    for k in ks:
        low = k.lower()
        if low not in seen:
            seen.add(low)
            dedup.append(k)
    return dedup

def chunk_keywords(kw: List[str], lang: Optional[str], only_replies: bool, exclude_retweets: bool) -> List[str]:
    """
    Build multiple OR-queries that fit under X API's ~512 char limit.
    Each chunk looks like: ("w1" OR "w2" OR ...) lang:en -is:retweet is:reply
    """
    filters = []
    if lang: filters.append(f"lang:{lang}")
    if exclude_retweets: filters.append("-is:retweet")
    if only_replies: filters.append("is:reply")
    filter_str = " ".join(filters)

    chunks, cur, cur_len = [], [], len(filter_str) + 5  # base len
    for w in kw:
        piece = f'"{w}"'
        add_len = (4 if cur else 0) + len(piece)  # OR + token
        if cur and (cur_len + add_len) > 490:  # keep margin <512
            query = "(" + " OR ".join([f'"{x}"' for x in cur]) + ")"
            q = (query + " " + filter_str).strip()
            chunks.append(q)
            cur, cur_len = [w], len(filter_str) + 5 + len(piece)
        else:
            cur.append(w)
            cur_len += add_len
    if cur:
        query = "(" + " OR ".join([f'"{x}"' for x in cur]) + ")"
        q = (query + " " + filter_str).strip()
        chunks.append(q)
    return chunks

# ----------------- Search -----------------
def search_chunk(query: str, limit: int, start_time: Optional[str], end_time: Optional[str]) -> List[Dict]:
    rows: List[Dict] = []
    next_token, fetched = None, 0
    while fetched < limit:
        try:
            resp = client.search_recent_tweets(
                query=query,
                max_results=min(100, limit - fetched),
                next_token=next_token,
                start_time=start_time,   # ISO 8601 e.g. "2025-08-15T00:00:00Z" (optional)
                end_time=end_time,       # ISO 8601 (optional)
                tweet_fields=[
                    "created_at","lang","public_metrics","conversation_id",
                    "in_reply_to_user_id","possibly_sensitive","source"
                ],
                expansions=["author_id"],
                user_fields=["name","username"]
            )
        except tweepy.TooManyRequests:
            print("[rate-limit] stopping this chunk early to avoid long sleep.", file=sys.stderr)
            break
        except tweepy.Forbidden:
            print("[forbidden] this endpoint not available on current tier.", file=sys.stderr)
            break
        except Exception as e:
            print(f"[error] {e}", file=sys.stderr)
            break

        if not resp or not resp.data:
            break

        u_map = build_users_map(resp.includes)
        for t in resp.data:
            rows.append(mk_row(t, u_map))
        fetched += len(resp.data)
        next_token = resp.meta.get("next_token")
        if not next_token:
            break
    return rows

def dedup_by_id(rows: List[Dict]) -> List[Dict]:
    seen, out = set(), []
    for r in rows:
        tid = str(r.get("tweet_id"))
        if tid not in seen:
            seen.add(tid)
            out.append(r)
    return out

# ----------------- Main runner -----------------
def run(keywords: List[str],
        keywords_file: Optional[str],
        out_name: str,
        per_chunk_limit: int,
        lang: Optional[str],
        only_replies: bool,
        exclude_retweets: bool,
        start_time: Optional[str],
        end_time: Optional[str]):
    ensure_dir(DATA_DIR)
    kw = read_keywords(keywords, keywords_file)
    if not kw:
        print("No keywords provided.", file=sys.stderr)
        return

    print(f"[config] keywords={len(kw)}; lang={lang}; replies_only={only_replies}; exclude_retweets={exclude_retweets}")
    chunks = chunk_keywords(kw, lang, only_replies, exclude_retweets)
    print(f"[query] generated {len(chunks)} chunks.")

    all_rows: List[Dict] = []
    for i, q in enumerate(chunks, 1):
        print(f"[search] chunk {i}/{len(chunks)} → {q[:80]}{'...' if len(q)>80 else ''}")
        rows = search_chunk(q, per_chunk_limit, start_time, end_time)
        print(f"[search] chunk {i} got {len(rows)} rows.")
        all_rows.extend(rows)

    all_rows = dedup_by_id(all_rows)
    base = f"search_{out_name}".replace(" ", "_")
    jsonl_path = os.path.join(DATA_DIR, f"{base}.jsonl")
    csv_path = os.path.join(DATA_DIR, f"{base}.csv")
    jsonl_write(jsonl_path, all_rows)
    to_csv(csv_path, all_rows)
    print(f"[done] saved {len(all_rows)} rows → {csv_path} & {jsonl_path}")

if __name__ == "__main__":
    import argparse
    ap = argparse.ArgumentParser(description="Search tweets for abusive/bad words and save to CSV + JSONL")
    ap.add_argument("--keywords", nargs="*", default=[], help="Keywords/phrases (quoted automatically)")
    ap.add_argument("--keywords-file", help="A text file with one keyword per line (comments with # allowed)")
    ap.add_argument("--name", default="abusive", help="Output name suffix, e.g. 'abusive_t1'")
    ap.add_argument("--limit", type=int, default=300, help="Max tweets per query chunk (each chunk paginates up to this)")
    ap.add_argument("--lang", default="en", help="Language filter, e.g. en, hi (omit for no filter)")
    ap.add_argument("--replies-only", action="store_true", help="Add is:reply to bias towards comments/replies")
    ap.add_argument("--include-retweets", action="store_true", help="Include retweets (default is to exclude)")
    ap.add_argument("--start-time", help="ISO 8601 start time (e.g. 2025-08-15T00:00:00Z)")
    ap.add_argument("--end-time", help="ISO 8601 end time")

    args = ap.parse_args()
    run(
        keywords=args.keywords,
        keywords_file=args.keywords_file,
        out_name=args.name,
        per_chunk_limit=max(1, args.limit),
        lang=(args.lang or None),
        only_replies=args.replies_only,
        exclude_retweets=not args.include_retweets,
        start_time=args.start_time,
        end_time=args.end_time,
    )
