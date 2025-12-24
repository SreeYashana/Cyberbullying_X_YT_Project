import pandas as pd
import os

os.makedirs("data", exist_ok=True)

rows = [
    {"tweet_id":"demo1","text":"You are an idiot. This is stupid.", "created_at":"2025-12-23", "like_count":0,"retweet_count":0,"reply_count":0,"quote_count":0},
    {"tweet_id":"demo2","text":"I hate you. Shut up moron.", "created_at":"2025-12-23", "like_count":0,"retweet_count":0,"reply_count":0,"quote_count":0},
    {"tweet_id":"demo3","text":"This is fucking insane. What an asshole.", "created_at":"2025-12-23", "like_count":0,"retweet_count":0,"reply_count":0,"quote_count":0},
    {"tweet_id":"demo4","text":"Neutral post about weather and tech.", "created_at":"2025-12-23", "like_count":0,"retweet_count":0,"reply_count":0,"quote_count":0},
]

df = pd.DataFrame(rows)
df.to_csv("data/catturd2_tweets.csv", index=False, encoding="utf-8")
print("✅ Created data/catturd2_tweets.csv with demo tweets:", len(df))
