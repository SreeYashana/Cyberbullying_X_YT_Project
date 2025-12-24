import pandas as pd
import random

# -----------------------------
# Load real data
# -----------------------------
FILES = [
    "data/search_yashana345-isretweet.csv",
    "data/yashana345_mentions.csv",
    "data/elonmusk_tweets.csv"
]

dfs = []
for f in FILES:
    try:
        d = pd.read_csv(f)
        if "text" in d.columns:
            dfs.append(d[["text"]])
    except:
        pass

df = pd.concat(dfs, ignore_index=True)
df = df.dropna().drop_duplicates()

# -----------------------------
# Label real data
# -----------------------------
HARMFUL_WORDS = [
    "idiot","stupid","hate","kill","die","shut up",
    "scam","fraud","pump","crypto","loser","trash",
    "bitch","asshole"
]

def label_text(text):
    t = text.lower()
    for w in HARMFUL_WORDS:
        if w in t:
            return 1
    return 0

df["label"] = df["text"].apply(label_text)

# -----------------------------
# Synthetic augmentation
# -----------------------------
harmful_templates = [
    "you are stupid",
    "i hate you",
    "shut up idiot",
    "go die",
    "you are useless",
    "worst person ever",
    "this is a scam",
    "fraud account",
    "crypto pump scam",
    "you are trash",
    "loser",
    "fake account",
]

neutral_templates = [
    "good morning everyone",
    "today is a nice day",
    "happy to be here",
    "thanks for sharing",
    "this is interesting",
    "great work",
    "nice post",
    "learning new things",
]

real_harmful = df[df["label"] == 1]
real_neutral = df[df["label"] == 0]

TARGET_PER_CLASS = 80

synthetic_rows = []

# Add synthetic harmful samples if needed
while len(real_harmful) + sum(r["label"]==1 for r in synthetic_rows) < TARGET_PER_CLASS:
    synthetic_rows.append({
        "text": random.choice(harmful_templates),
        "label": 1
    })

# Add synthetic neutral samples if needed
while len(real_neutral) + sum(r["label"]==0 for r in synthetic_rows) < TARGET_PER_CLASS:
    synthetic_rows.append({
        "text": random.choice(neutral_templates),
        "label": 0
    })

synthetic_df = pd.DataFrame(synthetic_rows)

# -----------------------------
# Final dataset
# -----------------------------
final_df = pd.concat([df, synthetic_df], ignore_index=True)
final_df = final_df.sample(frac=1, random_state=42).reset_index(drop=True)

final_df.to_csv("dataset.csv", index=False, encoding="utf-8")

print("✅ FINAL DATASET READY")
print("Total samples:", len(final_df))
print(final_df["label"].value_counts())
