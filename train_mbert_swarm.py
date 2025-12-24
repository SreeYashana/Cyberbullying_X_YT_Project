import json
import random
import os
import numpy as np
import pandas as pd
import torch

from sklearn.model_selection import train_test_split
from sklearn.metrics import f1_score, accuracy_score

from transformers import (
    BertTokenizer,
    BertForSequenceClassification,
    Trainer,
    TrainingArguments,
)

# -----------------------
# CONFIG
# -----------------------
MODEL_NAME = "bert-base-multilingual-cased"
DATASET_PATH = "dataset.csv"

SWARM_SIZE = 4
ITERATIONS = 3
TRIAL_EPOCHS = 1
FINAL_EPOCHS = 3

SEED = 42
random.seed(SEED)
np.random.seed(SEED)
torch.manual_seed(SEED)

# -----------------------
# SEARCH SPACE
# -----------------------
LR_SPACE = [2e-5, 3e-5, 5e-5]
BATCH_SPACE = [8, 16]
DROPOUT_SPACE = [0.2, 0.3, 0.4]
MAX_LEN_SPACE = [96, 128]

# -----------------------
# DATASET
# -----------------------
class SimpleDataset(torch.utils.data.Dataset):
    def __init__(self, encodings, labels):
        self.enc = encodings
        self.labels = labels

    def __getitem__(self, idx):
        item = {k: torch.tensor(v[idx]) for k, v in self.enc.items()}
        item["labels"] = torch.tensor(self.labels[idx])
        return item

    def __len__(self):
        return len(self.labels)

# -----------------------
# UTILS
# -----------------------
def compute_metrics(eval_pred):
    logits, labels = eval_pred
    preds = np.argmax(logits, axis=1)
    return {
        "accuracy": accuracy_score(labels, preds),
        "f1": f1_score(labels, preds, zero_division=0),
    }

def sample_params():
    return {
        "learning_rate": random.choice(LR_SPACE),
        "batch_size": random.choice(BATCH_SPACE),
        "dropout": random.choice(DROPOUT_SPACE),
        "max_len": random.choice(MAX_LEN_SPACE),
    }

# -----------------------
# TRAIN + SCORE (FAST)
# -----------------------
def train_and_score(params, X_train, y_train, X_val, y_val):
    tokenizer = BertTokenizer.from_pretrained(MODEL_NAME)

    train_enc = tokenizer(X_train, truncation=True, padding=True, max_length=params["max_len"])
    val_enc = tokenizer(X_val, truncation=True, padding=True, max_length=params["max_len"])

    train_ds = SimpleDataset(train_enc, y_train)
    val_ds = SimpleDataset(val_enc, y_val)

    model = BertForSequenceClassification.from_pretrained(MODEL_NAME, num_labels=2)
    model.config.hidden_dropout_prob = params["dropout"]
    model.config.attention_probs_dropout_prob = params["dropout"]

    args = TrainingArguments(
        output_dir="tmp_swarm",
        learning_rate=params["learning_rate"],
        per_device_train_batch_size=params["batch_size"],
        per_device_eval_batch_size=params["batch_size"],
        num_train_epochs=TRIAL_EPOCHS,
        eval_strategy="epoch",
        save_strategy="no",
        report_to="none",
        logging_steps=50,
    )

    trainer = Trainer(
        model=model,
        args=args,
        train_dataset=train_ds,
        eval_dataset=val_ds,
        compute_metrics=compute_metrics,
    )

    trainer.train()
    metrics = trainer.evaluate()
    return metrics["eval_f1"]

# -----------------------
# MAIN
# -----------------------
def main():
    df = pd.read_csv(DATASET_PATH).dropna()

    texts = df["text"].astype(str).tolist()
    labels = df["label"].astype(int).tolist()

    print("Total samples:", len(labels))
    print(pd.Series(labels).value_counts())

    # FIRST SPLIT (SAFE)
    X_train, X_temp, y_train, y_temp = train_test_split(
        texts, labels, test_size=0.3, random_state=SEED
    )

    # SECOND SPLIT (DEFENSIVE)
    if len(X_temp) < 4:
        X_val, y_val = X_temp, y_temp
        X_test, y_test = X_temp, y_temp
    else:
        X_val, X_test, y_val, y_test = train_test_split(
            X_temp, y_temp, test_size=0.5, random_state=SEED
        )

    best_params = None
    best_f1 = -1

    print("\n🚀 Swarm optimization started")

    for it in range(ITERATIONS):
        print(f"\nIteration {it + 1}/{ITERATIONS}")

        for _ in range(SWARM_SIZE):
            params = sample_params()
            print("Testing:", params)

            f1 = train_and_score(params, X_train, y_train, X_val, y_val)
            print(" → F1:", round(f1, 4))

            if f1 > best_f1:
                best_f1 = f1
                best_params = params
                print(" ⭐ New BEST")

    print("\n✅ Best Params:", best_params)
    print("Best Validation F1:", best_f1)

    with open("best_swarm_params.json", "w") as f:
        json.dump(best_params, f, indent=2)

    print("\n🎉 Swarm optimization completed successfully")

if __name__ == "__main__":
    main()
