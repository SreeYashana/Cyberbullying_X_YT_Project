from fastapi import FastAPI
from pydantic import BaseModel
from fastapi.middleware.cors import CORSMiddleware
import torch
from transformers import BertTokenizer, BertForSequenceClassification

app = FastAPI(title="Swarm-mBERT Harmful Tweet API")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],  # local dev
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

MODEL_DIR = "swarm_final_model"
tokenizer = BertTokenizer.from_pretrained(MODEL_DIR)
model = BertForSequenceClassification.from_pretrained(MODEL_DIR)
model.eval()

class PredictReq(BaseModel):
    text: str

class BatchReq(BaseModel):
    texts: list[str]

@app.get("/")
def home():
    return {
        "message": "✅ API is running",
        "docs": "http://127.0.0.1:8000/docs",
        "predict": "POST /predict",
        "predict_batch": "POST /predict_batch",
    }

@app.post("/predict")
def predict(req: PredictReq):
    text = (req.text or "").strip()
    if not text:
        return {"label": None, "meaning": None, "error": "Empty text"}

    inputs = tokenizer(text, return_tensors="pt", truncation=True, padding=True, max_length=128)
    with torch.no_grad():
        logits = model(**inputs).logits
        pred = int(torch.argmax(logits, dim=1).item())

    return {"label": pred, "meaning": "harmful" if pred == 1 else "neutral"}

@app.post("/predict_batch")
def predict_batch(req: BatchReq):
    texts = [t.strip() for t in (req.texts or []) if t and t.strip()]
    if not texts:
        return {"labels": [], "meanings": [], "error": "No valid texts"}

    inputs = tokenizer(texts, return_tensors="pt", truncation=True, padding=True, max_length=128)
    with torch.no_grad():
        logits = model(**inputs).logits
        preds = torch.argmax(logits, dim=1).tolist()

    meanings = ["harmful" if p == 1 else "neutral" for p in preds]
    return {"labels": preds, "meanings": meanings}
