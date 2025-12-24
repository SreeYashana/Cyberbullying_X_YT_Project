import json
import numpy as np
import pandas as pd
import torch

from sklearn.model_selection import train_test_split
from sklearn.metrics import accuracy_score, f1_score
from transformers import BertTokenizer, BertForSequenceClassification, Trainer, TrainingArguments

MODEL = "bert-base-multilingual-cased"

best = json.load(open("best_swarm_params.json", "r", encoding="utf-8"))

df = pd.read_csv("dataset.csv").dropna()
texts = df["text"].astype(str).tolist()
labels = df["label"].astype(int).tolist()

X_train, X_test, y_train, y_test = train_test_split(
    texts, labels, test_size=0.2, random_state=42
)

tokenizer = BertTokenizer.from_pretrained(MODEL)

def tok(x):
    return tokenizer(x, truncation=True, padding=True, max_length=int(best["max_len"]))

class DS(torch.utils.data.Dataset):
    def __init__(self, enc, lab):
        self.enc = enc
        self.lab = lab
    def __len__(self): return len(self.lab)
    def __getitem__(self, i):
        item = {k: torch.tensor(v[i]) for k, v in self.enc.items()}
        item["labels"] = torch.tensor(self.lab[i])
        return item

train_ds = DS(tok(X_train), y_train)
test_ds  = DS(tok(X_test), y_test)

model = BertForSequenceClassification.from_pretrained(MODEL, num_labels=2)
model.config.hidden_dropout_prob = float(best["dropout"])
model.config.attention_probs_dropout_prob = float(best["dropout"])

def metrics(p):
    preds = np.argmax(p.predictions, axis=1)
    return {
        "accuracy": accuracy_score(p.label_ids, preds),
        "f1": f1_score(p.label_ids, preds, zero_division=0),
    }

args = TrainingArguments(
    output_dir="swarm_final_model",
    learning_rate=float(best["learning_rate"]),
    per_device_train_batch_size=int(best["batch_size"]),
    per_device_eval_batch_size=int(best["batch_size"]),
    num_train_epochs=3,
    eval_strategy="epoch",
    save_strategy="epoch",
    report_to="none",
)

trainer = Trainer(
    model=model,
    args=args,
    train_dataset=train_ds,
    eval_dataset=test_ds,
    compute_metrics=metrics
)

print("✅ Training FINAL model with:", best)
trainer.train()
print("✅ FINAL TEST METRICS:", trainer.evaluate())

trainer.save_model("swarm_final_model")
tokenizer.save_pretrained("swarm_final_model")
print("✅ Saved to swarm_final_model/")
