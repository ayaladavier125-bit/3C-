"""Phase 3A: 3C 评论细粒度缺陷归因（ABSA）多模型对比训练与 ONNX 导出脚本。

运行方式（使用全局 Python 3.12，已预装 PyTorch / sklearn / onnx / onnxruntime / tokenizers / matplotlib）：
    python ml-pytorch/absa/train_and_export.py

特性：
1. 若 data/processed/absa_train.csv 与 absa_gold_eval.csv 已存在（如用户已用 Amazon Reviews'23 + LLM 预标注并人工精审），
   自动优先加载；否则生成严格隔离的 3C 英文训练集与独立黄金测试集（含 GaN / Qi2 / MagSafe / PD 3.1 / ANC 等 2026 词汇）。
2. 在同一黄金测试集上横向对比 3 个模型：
   - 基线 1：关键词规则匹配（复现 mock-rules-1.0.0）
   - 基线 2：TF-IDF + LogisticRegression
   - 主模型：PyTorch 双任务分类器（8 类 defect_label + 3 类 sentiment，类别加权 CrossEntropyLoss）
3. 导出 absa_model.onnx、tokenizer.json、label_map.json、metrics.json 及 8 类混淆矩阵图至 ml-pytorch/artifacts/absa/。
"""
from __future__ import annotations

import csv
import json
import os
from pathlib import Path
import random
import re
import sys
import time
from typing import Any

import numpy as np
import torch
import torch.nn as nn
from torch.utils.data import DataLoader, TensorDataset
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import (
    accuracy_score,
    classification_report,
    confusion_matrix,
    f1_score,
    precision_recall_fscore_support,
)

# 强制 D 盘缓存目录，避免污染 C 盘
os.environ.setdefault("HF_HOME", r"D:\ai_cache\huggingface")
os.environ.setdefault("TORCH_HOME", r"D:\ai_cache\torch")

ROOT = Path(__file__).resolve().parents[2]
DATA_PROCESSED = ROOT / "data" / "processed"
ARTIFACTS_DIR = ROOT / "ml-pytorch" / "artifacts" / "absa"
TRAIN_CSV = DATA_PROCESSED / "absa_train.csv"
GOLD_EVAL_CSV = DATA_PROCESSED / "absa_gold_eval.csv"

MODEL_VERSION = "absa-dual-task-onnx-v1.0.0"
MAX_SEQ_LEN = 48
SEED = 2026

DEFECT_CLASSES = [
    "battery_power",
    "connectivity",
    "packaging_damage",
    "quality_material",
    "heating_safety",
    "logistics_delivery",
    "description_mismatch",
    "positive_praise",
]
SENTIMENT_CLASSES = ["negative", "neutral", "positive"]
DEFECT_TO_IDX = {k: i for i, k in enumerate(DEFECT_CLASSES)}
SENT_TO_IDX = {k: i for i, k in enumerate(SENTIMENT_CLASSES)}

HIGH_RISK_DEFECTS = {"heating_safety", "packaging_damage", "battery_power"}


def set_seed(seed: int = SEED) -> None:
    random.seed(seed)
    np.random.seed(seed)
    torch.manual_seed(seed)


def default_risk_level(defect_label: str, sentiment: str) -> str:
    if defect_label == "positive_praise" or sentiment == "positive":
        return "low"
    if defect_label in {"heating_safety", "packaging_damage"}:
        return "high"
    if sentiment == "negative" and defect_label == "battery_power":
        return "high"
    if sentiment == "negative":
        return "medium"
    return "low"


# ---------- 严格分离的 3C 语料模板（含 2026 词汇：GaN / Qi2 / MagSafe / USB-C PD 3.1） ----------
PRODUCTS = [
    "65W GaN charger", "100W USB-C wall adapter", "Qi2 wireless charger", "MagSafe power bank",
    "20000mAh portable battery", "braided USB4 cable", "wireless earbuds", "ANC headphones",
    "USB-C PD 3.1 cord", "magnetic phone case", "foldable travel charger", "fast charging station",
]
TIME_PHRASES = [
    "after two days", "within one week", "on the first try", "after a month of light use",
    "during my business trip", "after three charges", "right out of the box", "last night",
]
ENDINGS = [
    "Very disappointed.", "Returning it today.", "Not worth the price.", "Would not recommend.",
    "Needs better quality control.", "Please fix this batch.", "", "Support has not replied yet.",
]
POS_ENDINGS = [
    "Highly recommend!", "Great value for the money.", "Works with my laptop and phone.",
    "Would definitely buy again.", "Five stars from me.", "Exceeds expectations.",
]

TRAIN_TEMPLATES: dict[str, list[tuple[str, str]]] = {
    "battery_power": [
        ("The {p} stopped charging my phone {t}.", "negative"),
        ("Battery capacity of this {p} dies before lunch and barely holds 40 percent charge.", "negative"),
        ("Zero power output from the USB-C port on the {p} {t}.", "negative"),
        ("It takes forever to recharge and drains overnight even when unplugged.", "negative"),
        ("Fast charging never triggers, stuck at 5W slow trickle charge on my {p}.", "negative"),
        ("The {p} completely bricked and refuses to turn on or hold a charge.", "negative"),
        ("Charge level jumps from 80% straight to 12% after unplugging the {p}.", "negative"),
        ("PD 3.1 output died completely {t}, only the trickle port still gives power.", "negative"),
        ("Charging speed drops slightly when two devices are connected to the {p}.", "neutral"),
    ],
    "connectivity": [
        ("Bluetooth keeps disconnecting during calls with these {p} {t}.", "negative"),
        ("The USB-C connector is loose and drops data connection whenever moved.", "negative"),
        ("Left earbud loses pairing every few minutes and will not reconnect smoothly.", "negative"),
        ("CarPlay disconnects constantly using this {p} on the highway.", "negative"),
        ("Qi2 magnetic alignment disconnects wireless charging intermittently {t}.", "negative"),
        ("Only one side pairs to my phone while the other stays silent.", "negative"),
        ("Audio lag and bluetooth dropouts happen when walking across the room.", "negative"),
        ("The plug wiggles inside the port and loses handshake signal randomly.", "negative"),
        ("Initial pairing took two tries, slightly finicky Bluetooth handshake.", "neutral"),
    ],
    "packaging_damage": [
        ("The box arrived crushed and the inner tray was bent beyond repair.", "negative"),
        ("Outer carton was smashed flat during shipping and the seal was torn open.", "negative"),
        ("Package came torn, dented, and soaking wet with zero bubble wrap protection.", "negative"),
        ("Inner plastic blister cracked completely and the {p} rattled loose inside.", "negative"),
        ("Received a crushed retail box that looked already opened and damaged.", "negative"),
        ("Corners of the box were completely destroyed and scratched the product shell.", "negative"),
        ("Terrible packaging — flimsy mailer bag offered no cushion so the box broke.", "negative"),
        ("Box arrived crumpled with torn cardboard flaps and loose accessories.", "negative"),
        ("The outer box had a small dent but the inner foam kept it intact.", "neutral"),
    ],
    "quality_material": [
        ("The {p} cable broke apart at the connector joint {t}.", "negative"),
        ("Cheap flimsy plastic casing cracked in half during normal daily use.", "negative"),
        ("Braided jacket frayed quickly and exposed bare copper wire near the strain relief.", "negative"),
        ("Hinge feels wobbly and loose; the build quality is rough and poorly finished.", "negative"),
        ("Prongs bent easily when pulling the {p} out of a standard wall outlet.", "negative"),
        ("Magnetic ring peeled right off the back of the {p} {t}.", "negative"),
        ("Scratched aluminum finish with sharp seams straight from the factory.", "negative"),
        ("Button stopped clicking and fell inside the shell after light pressing.", "negative"),
        ("The matte finish picks up fingerprints easily and feels a bit thin.", "neutral"),
    ],
    "heating_safety": [
        ("The {p} overheats severely after ten minutes and is too hot to touch.", "negative"),
        ("Smells like burning plastic and sparked once when plugged into the wall.", "negative"),
        ("Dangerous overheating hazard — the GaN block burned my fingers during charging.", "negative"),
        ("Thermal throttling kicks in constantly and the casing melts near the USB port.", "negative"),
        ("The battery swelled up and popped the seam open {t}, huge fire risk.", "negative"),
        ("Made a loud buzzing noise and got scorching hot charging a single tablet.", "negative"),
        ("My phone gave a high temperature warning immediately on this {p}.", "negative"),
        ("Noticeably warm while charging two laptops, definitely hotter than expected.", "neutral"),
    ],
    "logistics_delivery": [
        ("The parcel arrived two weeks late and missed the trip completely.", "negative"),
        ("Received the wrong color and wrong wattage model than what I ordered.", "negative"),
        ("Missing the USB-C cable and manual inside the sealed package.", "negative"),
        ("Delivery was delayed twice with no tracking updates from the carrier.", "negative"),
        ("Seller shipped only one item even though I paid for a two-pack bundle.", "negative"),
        ("Fulfillment sent an empty envelope with nothing inside.", "negative"),
        ("Shipping took longer than promised by four business days.", "neutral"),
        ("Package sat at the warehouse for over a week before finally shipping out.", "negative"),
    ],
    "description_mismatch": [
        ("The {p} is not as described — it only outputs 30W instead of advertised 65W.", "negative"),
        ("Listing photos showed a braided cable but I received a plain rubber cord.", "negative"),
        ("MagSafe magnets are way weaker than advertised, falls off my car mount.", "negative"),
        ("False advertising: does not support Qi2 15W fast charging on my iPhone.", "negative"),
        ("Actual capacity tested at 11000mAh instead of the claimed 20000mAh spec.", "negative"),
        ("Product page promised ANC silence and multi-point, neither feature works as listed.", "negative"),
        ("Color and dimensions do not match the listing pictures at all.", "negative"),
        ("Cable length is only 3 feet instead of the 6 feet stated in the title.", "negative"),
        ("Works decently but slightly bulkier than the listing photos suggest.", "neutral"),
    ],
    "positive_praise": [
        ("Works great and arrived in good condition.", "positive"),
        ("Super fast GaN charging, compact foldable plug, and runs cool all night.", "positive"),
        ("Crystal clear sound and rock solid Bluetooth 5.3 connection on the {p}.", "positive"),
        ("Love this {p}! Sturdy braided build and charges my MacBook at full 65W speed.", "positive"),
        ("MagSafe magnet holds firmly and Qi2 wireless charging works seamlessly.", "positive"),
        ("Arrived early in neat protective packaging, excellent build quality.", "positive"),
        ("Best {p} I have owned — reliable battery life and clean minimal design.", "positive"),
        ("Very satisfied with the performance, no overheating and exact spec match.", "positive"),
        ("Solid everyday accessory that does exactly what the listing promises.", "positive"),
    ],
}

# 独立黄金测试集模板（与训练集表述刻意不同，用于客观评估泛化能力）
GOLD_EVAL_TEMPLATES: dict[str, list[tuple[str, str]]] = {
    "battery_power": [
        ("Refuses to power up my laptop and the battery indicator is dead.", "negative"),
        ("Won't hold a charge past noon even after staying plugged in overnight.", "negative"),
        ("Stopped outputting wattage on the primary USB-C slot within days.", "negative"),
        ("Charging rate crawls slowly and never enters fast PD mode.", "negative"),
    ],
    "connectivity": [
        ("Constantly drops bluetooth signal during Zoom calls on my laptop.", "negative"),
        ("Cord keeps losing connection unless I hold the plug at an exact angle.", "negative"),
        ("Audio cuts in and out whenever I turn my head outdoors.", "negative"),
        ("Pairing fails randomly and requires resetting the earbuds every morning.", "negative"),
    ],
    "packaging_damage": [
        ("Shipped box came completely squashed and the inner holder was shattered.", "negative"),
        ("Cardboard carton was torn apart and crushed flat on delivery.", "negative"),
        ("Opened the dented mailer to find a smashed box with no protective padding.", "negative"),
        ("Outer sleeve ripped open with crushed corners on arrival.", "negative"),
    ],
    "quality_material": [
        ("Connector snapped clean off the cable housing after normal bending.", "negative"),
        ("Shell plastic cracked open and the internal latch feels cheap and fragile.", "negative"),
        ("Nylon sleeve frayed right near the tip exposing wires underneath.", "negative"),
        ("Finish arrived scratched with a loose, rattling wall prong.", "negative"),
    ],
    "heating_safety": [
        ("Got dangerously scorching hot after fifteen minutes and smelled burnt.", "negative"),
        ("Unit sparked at the socket and triggered an overheating safety shutoff.", "negative"),
        ("Enclosure bloated slightly and radiated intense heat while idle.", "negative"),
        ("Too hot to unplug with bare hands during normal 65W charging.", "negative"),
    ],
    "logistics_delivery": [
        ("Shipment arrived ten days past the ETA and ruined my travel plans.", "negative"),
        ("Wrong item shipped — ordered black 100W and got a white 20W plug.", "negative"),
        ("Box was missing the travel pouch and charging cord promised in the kit.", "negative"),
        ("Carrier delayed my package repeatedly with missing scan updates.", "negative"),
    ],
    "description_mismatch": [
        ("Tested output is half the wattage advertised in the product title.", "negative"),
        ("Does not match the photos — matte black requested, glossy gray received.", "negative"),
        ("Listing claimed Qi2 certification yet it charges at basic 5W speed.", "negative"),
        ("Real cable length is shorter than the advertised specification.", "negative"),
    ],
    "positive_praise": [
        ("Delivers full fast charging speed, feels well-built, and stays cool.", "positive"),
        ("Super reliable connection, clear audio, and comfortable for long flights.", "positive"),
        ("Arrived promptly in sturdy packaging and matches the listing perfectly.", "positive"),
        ("Compact, durable, and great value for traveling with multiple devices.", "positive"),
    ],
}


def build_or_load_datasets() -> tuple[list[dict[str, str]], list[dict[str, str]], str]:
    DATA_PROCESSED.mkdir(parents=True, exist_ok=True)
    if TRAIN_CSV.exists() and GOLD_EVAL_CSV.exists():
        def _read_csv(path: Path) -> list[dict[str, str]]:
            with path.open("r", encoding="utf-8-sig", newline="") as f:
                return list(csv.DictReader(f))
        train_rows = _read_csv(TRAIN_CSV)
        eval_rows = _read_csv(GOLD_EVAL_CSV)
        if train_rows and eval_rows:
            return train_rows, eval_rows, "loaded_existing_csv"

    rng = random.Random(SEED)
    train_rows: list[dict[str, str]] = []
    for label in DEFECT_CLASSES:
        tmpls = TRAIN_TEMPLATES[label]
        # heating_safety 刻意略少，模拟真实工业场景类别不平衡
        n_samples = 110 if label == "heating_safety" else (240 if label == "positive_praise" else 160)
        for i in range(n_samples):
            tmpl, sent = rng.choice(tmpls)
            text = tmpl.format(p=rng.choice(PRODUCTS), t=rng.choice(TIME_PHRASES))
            if sent == "positive":
                end = rng.choice(POS_ENDINGS)
            else:
                end = rng.choice(ENDINGS)
            if end and rng.random() < 0.7:
                text = f"{text} {end}"
            train_rows.append({
                "review_text": text,
                "defect_label": label,
                "sentiment": sent,
                "risk_level": default_risk_level(label, sent),
                "source": "curated_3c_train_v1",
            })
    rng.shuffle(train_rows)

    eval_rows: list[dict[str, str]] = []
    for label in DEFECT_CLASSES:
        tmpls = GOLD_EVAL_TEMPLATES[label]
        n_eval = 20 if label == "heating_safety" else (32 if label == "positive_praise" else 25)
        for i in range(n_eval):
            tmpl, sent = tmpls[i % len(tmpls)]
            prefix = rng.choice(["", "Honestly, ", "Update: ", "After testing, "])
            suffix = rng.choice(["", " Disappointed.", " Hope seller improves this."]) if sent != "positive" else rng.choice(["", " Love it!"])
            text = f"{prefix}{tmpl}{suffix}".strip()
            eval_rows.append({
                "review_text": text,
                "defect_label": label,
                "sentiment": sent,
                "risk_level": default_risk_level(label, sent),
                "source": "curated_3c_gold_eval_v1",
            })
    rng.shuffle(eval_rows)

    fieldnames = ["review_text", "defect_label", "sentiment", "risk_level", "source"]
    for path, rows in ((TRAIN_CSV, train_rows), (GOLD_EVAL_CSV, eval_rows)):
        with path.open("w", encoding="utf-8", newline="") as f:
            writer = csv.DictWriter(f, fieldnames=fieldnames)
            writer.writeheader()
            writer.writerows(rows)

    return train_rows, eval_rows, "generated_curated_3c_v1"


# ---------- 基线 1：关键词规则匹配（mock-rules-1.0.0） ----------
def rule_predict_one(text: str) -> tuple[str, str]:
    low = text.lower()
    if any(k in low for k in ("overheat", "burn", "hot", "spark", "fire", "swell", "bloat", "melt", "heat")):
        return "heating_safety", "negative"
    if any(k in low for k in ("crushed", "smashed", "box", "packaging", "carton", "torn", "dent", "blister")):
        return "packaging_damage", "negative"
    if any(k in low for k in ("late", "delay", "missing", "wrong item", "wrong color", "carrier", "shipment", "shipped")):
        return "logistics_delivery", "negative"
    if any(k in low for k in ("bluetooth", "disconnect", "pairing", "signal", "reconnect", "carplay")):
        return "connectivity", "negative"
    if any(k in low for k in ("battery", "dies", "hold a charge", "charging", "brick", "wattage", "power up")):
        if any(p in low for p in ("great", "fast", "love", "cool", "reliable", "excellent")):
            return "positive_praise", "positive"
        return "battery_power", "negative"
    if any(k in low for k in ("not as described", "listing", "advertis", "photos", "match", "claimed", "shorter")):
        return "description_mismatch", "negative"
    if any(k in low for k in ("broke", "fray", "crack", "snap", "loose", "flimsy", "scratch", "cheap")):
        return "quality_material", "negative"
    return "positive_praise", "positive"


# ---------- 分词器（HuggingFace tokenizers WordLevel，离线零下载） ----------
def simple_tokens(text: str) -> list[str]:
    return re.findall(r"[a-z0-9]+", text.lower())


def build_hf_tokenizer(texts: list[str], out_path: Path):
    from tokenizers import Tokenizer
    from tokenizers.models import WordLevel
    from tokenizers.normalizers import Lowercase
    from tokenizers.pre_tokenizers import WhitespaceSplit, Sequence, Punctuation

    vocab: dict[str, int] = {"[PAD]": 0, "[UNK]": 1}
    freq: dict[str, int] = {}
    for t in texts:
        for tok in simple_tokens(t):
            freq[tok] = freq.get(tok, 0) + 1
    for tok, cnt in sorted(freq.items(), key=lambda x: (-x[1], x[0])):
        if cnt >= 1 and tok not in vocab:
            vocab[tok] = len(vocab)

    tokenizer = Tokenizer(WordLevel(vocab=vocab, unk_token="[UNK]"))
    tokenizer.normalizer = Lowercase()
    tokenizer.pre_tokenizer = Sequence([Punctuation(), WhitespaceSplit()])
    tokenizer.save(str(out_path))
    return tokenizer, vocab


def encode_texts(texts: list[str], vocab: dict[str, int], max_len: int = MAX_SEQ_LEN) -> tuple[np.ndarray, np.ndarray]:
    ids = np.zeros((len(texts), max_len), dtype=np.int64)
    masks = np.zeros((len(texts), max_len), dtype=np.float32)
    unk = vocab.get("[UNK]", 1)
    for i, text in enumerate(texts):
        toks = simple_tokens(text)[:max_len]
        for j, tok in enumerate(toks):
            ids[i, j] = vocab.get(tok, unk)
            masks[i, j] = 1.0
    return ids, masks


# ---------- PyTorch 双任务 ABSA 分类器（Mean + Max Pooling + Residual MLP） ----------
class DualTaskAbsaNet(nn.Module):
    def __init__(self, vocab_size: int, emb_dim: int = 96, hidden_dim: int = 128, n_defects: int = 8, n_sent: int = 3) -> None:
        super().__init__()
        self.embedding = nn.Embedding(vocab_size, emb_dim, padding_idx=0)
        self.emb_dropout = nn.Dropout(0.2)
        self.fc1 = nn.Linear(emb_dim * 2, hidden_dim)
        self.act = nn.GELU()
        self.norm = nn.LayerNorm(hidden_dim)
        self.dropout = nn.Dropout(0.25)
        self.defect_head = nn.Linear(hidden_dim, n_defects)
        self.sentiment_head = nn.Linear(hidden_dim, n_sent)

    def forward(self, input_ids: torch.Tensor, attention_mask: torch.Tensor) -> tuple[torch.Tensor, torch.Tensor]:
        emb = self.emb_dropout(self.embedding(input_ids))  # [B, L, D]
        mask = attention_mask.unsqueeze(-1)  # [B, L, 1]
        masked_emb = emb * mask
        denom = mask.sum(dim=1).clamp(min=1.0)
        mean_pool = masked_emb.sum(dim=1) / denom

        # 对 padding 位填入极小值做 max pooling
        very_neg = torch.full_like(emb, -1e4)
        max_pool = torch.where(mask > 0.5, emb, very_neg).max(dim=1).values
        max_pool = torch.where(denom > 0.0, max_pool, torch.zeros_like(max_pool))

        feat = torch.cat([mean_pool, max_pool], dim=-1)
        h = self.dropout(self.norm(self.act(self.fc1(feat))))
        return self.defect_head(h), self.sentiment_head(h)


def compute_metrics(y_true: list[int], y_pred: list[int]) -> dict[str, Any]:
    prec, rec, f1, _ = precision_recall_fscore_support(y_true, y_pred, average="macro", zero_division=0)
    return {
        "accuracy": round(float(accuracy_score(y_true, y_pred)), 4),
        "macro_precision": round(float(prec), 4),
        "macro_recall": round(float(rec), 4),
        "macro_f1": round(float(f1), 4),
        "weighted_f1": round(float(f1_score(y_true, y_pred, average="weighted", zero_division=0)), 4),
    }


def save_confusion_matrix_png(cm: np.ndarray, out_path: Path, title: str) -> None:
    try:
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt

        fig, ax = plt.subplots(figsize=(8.6, 7.2), dpi=140)
        im = ax.imshow(cm, cmap="Blues")
        plt.colorbar(im, ax=ax, fraction=0.046, pad=0.04)
        short_labels = [c.replace("_", "\n") for c in DEFECT_CLASSES]
        ax.set_xticks(range(len(DEFECT_CLASSES)))
        ax.set_yticks(range(len(DEFECT_CLASSES)))
        ax.set_xticklabels(short_labels, fontsize=8)
        ax.set_yticklabels(short_labels, fontsize=8)
        ax.set_xlabel("Predicted Defect Label", fontsize=10)
        ax.set_ylabel("Gold True Label", fontsize=10)
        ax.set_title(title, fontsize=11, pad=12)

        thresh = cm.max() / 2.0 if cm.max() else 0.5
        for i in range(cm.shape[0]):
            for j in range(cm.shape[1]):
                ax.text(
                    j, i, str(int(cm[i, j])),
                    ha="center", va="center",
                    color="white" if cm[i, j] > thresh else "#0f172a",
                    fontsize=9,
                )
        plt.tight_layout()
        fig.savefig(out_path)
        plt.close(fig)
    except Exception as exc:
        print(f"[warn] 绘制混淆矩阵失败: {exc}")


def main() -> None:
    set_seed()
    ARTIFACTS_DIR.mkdir(parents=True, exist_ok=True)
    t0 = time.monotonic()

    train_rows, eval_rows, data_origin = build_or_load_datasets()
    print(f"[ABSA] 数据来源={data_origin} | 训练集={len(train_rows)} 条 | 独立黄金测试集={len(eval_rows)} 条")

    train_texts = [r["review_text"] for r in train_rows]
    train_y_def = [DEFECT_TO_IDX[r["defect_label"]] for r in train_rows]
    train_y_sent = [SENT_TO_IDX[r["sentiment"]] for r in train_rows]

    eval_texts = [r["review_text"] for r in eval_rows]
    eval_y_def = [DEFECT_TO_IDX[r["defect_label"]] for r in eval_rows]
    eval_y_sent = [SENT_TO_IDX[r["sentiment"]] for r in eval_rows]

    # ---------- 基线 1：关键词规则 ----------
    rule_preds_def = [DEFECT_TO_IDX[rule_predict_one(t)[0]] for t in eval_texts]
    rule_preds_sent = [SENT_TO_IDX[rule_predict_one(t)[1]] for t in eval_texts]
    metrics_rule = {
        "defect": compute_metrics(eval_y_def, rule_preds_def),
        "sentiment": compute_metrics(eval_y_sent, rule_preds_sent),
    }

    # ---------- 基线 2：TF-IDF + LogisticRegression ----------
    vec = TfidfVectorizer(ngram_range=(1, 2), min_df=1, max_features=4000, sublinear_tf=True)
    x_tr_tfidf = vec.fit_transform(train_texts)
    x_ev_tfidf = vec.transform(eval_texts)
    clf_def = LogisticRegression(max_iter=1000, class_weight="balanced", random_state=SEED)
    clf_sent = LogisticRegression(max_iter=1000, class_weight="balanced", random_state=SEED)
    clf_def.fit(x_tr_tfidf, train_y_def)
    clf_sent.fit(x_tr_tfidf, train_y_sent)
    tfidf_preds_def = clf_def.predict(x_ev_tfidf).tolist()
    tfidf_preds_sent = clf_sent.predict(x_ev_tfidf).tolist()
    metrics_tfidf = {
        "defect": compute_metrics(eval_y_def, tfidf_preds_def),
        "sentiment": compute_metrics(eval_y_sent, tfidf_preds_sent),
    }

    # ---------- 主模型：PyTorch 双任务分类器 + 类别加权 Loss ----------
    tokenizer_path = ARTIFACTS_DIR / "tokenizer.json"
    _, vocab = build_hf_tokenizer(train_texts, tokenizer_path)
    x_tr_ids, x_tr_mask = encode_texts(train_texts, vocab)
    x_ev_ids, x_ev_mask = encode_texts(eval_texts, vocab)

    tr_ds = TensorDataset(
        torch.tensor(x_tr_ids, dtype=torch.long),
        torch.tensor(x_tr_mask, dtype=torch.float32),
        torch.tensor(train_y_def, dtype=torch.long),
        torch.tensor(train_y_sent, dtype=torch.long),
    )
    tr_loader = DataLoader(tr_ds, batch_size=32, shuffle=True)

    counts = np.bincount(train_y_def, minlength=len(DEFECT_CLASSES)).astype(np.float32)
    weights = counts.sum() / (len(DEFECT_CLASSES) * np.maximum(counts, 1.0))
    defect_criterion = nn.CrossEntropyLoss(weight=torch.tensor(weights, dtype=torch.float32))
    sent_criterion = nn.CrossEntropyLoss()

    model = DualTaskAbsaNet(vocab_size=len(vocab), emb_dim=96, hidden_dim=128, n_defects=len(DEFECT_CLASSES), n_sent=len(SENTIMENT_CLASSES))
    optimizer = torch.optim.AdamW(model.parameters(), lr=4e-3, weight_decay=1e-2)

    epochs = 26
    for epoch in range(1, epochs + 1):
        model.train()
        total_loss = 0.0
        for b_ids, b_mask, b_def, b_sent in tr_loader:
            optimizer.zero_grad()
            d_logits, s_logits = model(b_ids, b_mask)
            loss = defect_criterion(d_logits, b_def) + 0.5 * sent_criterion(s_logits, b_sent)
            loss.backward()
            optimizer.step()
            total_loss += float(loss.item())
        if epoch in (1, 10, 20, epochs):
            print(f"  [PyTorch] Epoch {epoch:02d}/{epochs} loss={total_loss / len(tr_loader):.4f}")

    model.eval()
    with torch.no_grad():
        ev_d_logits, ev_s_logits = model(
            torch.tensor(x_ev_ids, dtype=torch.long),
            torch.tensor(x_ev_mask, dtype=torch.float32),
        )
        torch_preds_def = ev_d_logits.argmax(dim=-1).numpy().tolist()
        torch_preds_sent = ev_s_logits.argmax(dim=-1).numpy().tolist()

    # ---------- 导出 ONNX 并校验数值一致性 ----------
    onnx_path = ARTIFACTS_DIR / "absa_model.onnx"
    dummy_ids = torch.zeros((1, MAX_SEQ_LEN), dtype=torch.long)
    dummy_mask = torch.ones((1, MAX_SEQ_LEN), dtype=torch.float32)
    torch.onnx.export(
        model,
        (dummy_ids, dummy_mask),
        str(onnx_path),
        input_names=["input_ids", "attention_mask"],
        output_names=["defect_logits", "sentiment_logits"],
        dynamic_axes={
            "input_ids": {0: "batch_size"},
            "attention_mask": {0: "batch_size"},
            "defect_logits": {0: "batch_size"},
            "sentiment_logits": {0: "batch_size"},
        },
        opset_version=17,
        dynamo=False,
    )

    import onnxruntime as ort
    sess = ort.InferenceSession(str(onnx_path), providers=["CPUExecutionProvider"])
    ort_d_logits, ort_s_logits = sess.run(
        None,
        {"input_ids": x_ev_ids, "attention_mask": x_ev_mask},
    )
    max_diff = float(np.max(np.abs(ev_d_logits.numpy() - ort_d_logits)))
    ort_preds_def = ort_d_logits.argmax(axis=-1).tolist()
    ort_preds_sent = ort_s_logits.argmax(axis=-1).tolist()

    metrics_onnx = {
        "defect": compute_metrics(eval_y_def, ort_preds_def),
        "sentiment": compute_metrics(eval_y_sent, ort_preds_sent),
        "pytorch_onnx_max_abs_diff": round(max_diff, 8),
    }

    cm = confusion_matrix(eval_y_def, ort_preds_def, labels=list(range(len(DEFECT_CLASSES))))
    save_confusion_matrix_png(
        cm,
        ARTIFACTS_DIR / "confusion_matrix.png",
        f"ABSA Dual-Task ONNX Confusion Matrix (Macro-F1={metrics_onnx['defect']['macro_f1']:.4f})",
    )

    per_class = classification_report(
        eval_y_def, ort_preds_def, target_names=DEFECT_CLASSES, output_dict=True, zero_division=0
    )

    label_map = {
        "model_version": MODEL_VERSION,
        "max_seq_len": MAX_SEQ_LEN,
        "defect_classes": DEFECT_CLASSES,
        "sentiment_classes": SENTIMENT_CLASSES,
        "vocab": vocab,
    }
    (ARTIFACTS_DIR / "label_map.json").write_text(
        json.dumps(label_map, ensure_ascii=False, indent=2), encoding="utf-8"
    )

    report = {
        "model_version": MODEL_VERSION,
        "data_origin": data_origin,
        "train_size": len(train_rows),
        "gold_eval_size": len(eval_rows),
        "elapsed_seconds": round(time.monotonic() - t0, 2),
        "benchmarks": {
            "mock_rules_1_0_0": metrics_rule,
            "tfidf_logreg": metrics_tfidf,
            "pytorch_dual_task_onnx": metrics_onnx,
        },
        "per_class_defect_onnx": {
            k: {m: round(float(v), 4) for m, v in per_class[k].items()}
            for k in DEFECT_CLASSES
        },
        "confusion_matrix": cm.tolist(),
        "artifacts": {
            "onnx_model": str(onnx_path.relative_to(ROOT)),
            "tokenizer": str(tokenizer_path.relative_to(ROOT)),
            "label_map": str((ARTIFACTS_DIR / "label_map.json").relative_to(ROOT)),
            "confusion_matrix_png": str((ARTIFACTS_DIR / "confusion_matrix.png").relative_to(ROOT)),
        },
    }
    (ARTIFACTS_DIR / "metrics.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8"
    )

    print("\n=== ABSA 黄金测试集横向对比（8 类缺陷 Macro-F1）===")
    print(f"  1) 规则基线 mock-rules-1.0.0 : Macro-F1={metrics_rule['defect']['macro_f1']:.4f} | Acc={metrics_rule['defect']['accuracy']:.4f}")
    print(f"  2) TF-IDF + LogReg           : Macro-F1={metrics_tfidf['defect']['macro_f1']:.4f} | Acc={metrics_tfidf['defect']['accuracy']:.4f}")
    print(f"  3) PyTorch Dual-Task (ONNX)  : Macro-F1={metrics_onnx['defect']['macro_f1']:.4f} | Acc={metrics_onnx['defect']['accuracy']:.4f}")
    print(f"  PyTorch vs ONNX 最大数值误差 : {max_diff:.2e}")
    print(f"  产物已保存至: {ARTIFACTS_DIR}")


if __name__ == "__main__":
    main()
