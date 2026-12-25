"""Phase 3A: 使用导出的 ONNX 模型对 MySQL ods_reviews 批量推理并幂等回写 ml_review_defects。

严格对齐 contracts/mysql_schema.sql：
- attribution_source = 'model_prediction'
- data_source = 'review_analysis'
- confidence 在 [0, 1] 范围内
- inferred_at >= reviewed_at

运行方式：
    python ml-pytorch/absa/batch_infer_to_mysql.py
"""
from __future__ import annotations

from datetime import datetime, timezone
import json
from pathlib import Path
import re
import sys

import numpy as np
import onnxruntime as ort
import pymysql

ROOT = Path(__file__).resolve().parents[2]
ARTIFACTS_DIR = ROOT / "ml-pytorch" / "artifacts" / "absa"
ENV_FILE = ROOT / "backend-fastapi" / ".env"


def load_env(path: Path) -> dict[str, str]:
    cfg: dict[str, str] = {}
    if not path.exists():
        return cfg
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        cfg[k.strip()] = v.strip()
    return cfg


def softmax(x: np.ndarray) -> np.ndarray:
    e = np.exp(x - np.max(x, axis=-1, keepdims=True))
    return e / np.sum(e, axis=-1, keepdims=True)


def encode_texts(texts: list[str], vocab: dict[str, int], max_len: int) -> tuple[np.ndarray, np.ndarray]:
    ids = np.zeros((len(texts), max_len), dtype=np.int64)
    masks = np.zeros((len(texts), max_len), dtype=np.float32)
    unk = vocab.get("[UNK]", 1)
    for i, text in enumerate(texts):
        toks = re.findall(r"[a-z0-9]+", (text or "").lower())[:max_len]
        for j, tok in enumerate(toks):
            ids[i, j] = vocab.get(tok, unk)
            masks[i, j] = 1.0
    return ids, masks


def compute_risk_level(defect_label: str, sentiment: str, rating: int) -> str:
    if defect_label == "positive_praise" or sentiment == "positive":
        return "low"
    if defect_label in {"heating_safety", "packaging_damage"}:
        return "high"
    if rating <= 1 and defect_label == "battery_power":
        return "high"
    if rating <= 2 or sentiment == "negative":
        return "medium"
    return "low"


def main() -> None:
    label_map = json.loads((ARTIFACTS_DIR / "label_map.json").read_text(encoding="utf-8"))
    vocab = label_map["vocab"]
    max_len = int(label_map["max_seq_len"])
    defect_classes = label_map["defect_classes"]
    sent_classes = label_map["sentiment_classes"]
    model_version = label_map["model_version"]

    sess = ort.InferenceSession(str(ARTIFACTS_DIR / "absa_model.onnx"), providers=["CPUExecutionProvider"])
    env = load_env(ENV_FILE)
    conn = pymysql.connect(
        host=env.get("MYSQL_HOST", "127.0.0.1"),
        port=int(env.get("MYSQL_PORT", "3306")),
        user=env.get("MYSQL_USER", "root"),
        password=env.get("MYSQL_PASSWORD", ""),
        database=env.get("MYSQL_DATABASE", "amazon_3c_dss"),
        charset="utf8mb4",
        autocommit=False,
    )

    try:
        with conn.cursor() as cur:
            cur.execute("SELECT review_id, sku_id, review_text, rating FROM ods_reviews;")
            rows = cur.fetchall()
            if not rows:
                print("[batch_infer] ods_reviews 为空，跳过。")
                return

            texts = [r[2] for r in rows]
            ids, masks = encode_texts(texts, vocab, max_len)
            d_logits, s_logits = sess.run(None, {"input_ids": ids, "attention_mask": masks})
            d_probs = softmax(d_logits)
            s_probs = softmax(s_logits)

            now = datetime.now(timezone.utc).replace(tzinfo=None)
            upsert_sql = """
                INSERT INTO ml_review_defects (
                    review_id, sku_id, sentiment, defect_label, risk_level,
                    confidence, attribution_source, model_version, inferred_at, data_source
                ) VALUES (%s, %s, %s, %s, %s, %s, 'model_prediction', %s, %s, 'review_analysis')
                ON DUPLICATE KEY UPDATE
                    sentiment = VALUES(sentiment),
                    defect_label = VALUES(defect_label),
                    risk_level = VALUES(risk_level),
                    confidence = VALUES(confidence),
                    inferred_at = VALUES(inferred_at);
            """
            params = []
            for idx, (review_id, sku_id, _text, rating) in enumerate(rows):
                d_i = int(np.argmax(d_probs[idx]))
                s_i = int(np.argmax(s_probs[idx]))
                defect_label = defect_classes[d_i]
                sentiment = sent_classes[s_i]
                confidence = round(float(d_probs[idx, d_i]), 6)
                risk_level = compute_risk_level(defect_label, sentiment, int(rating))
                params.append((review_id, sku_id, sentiment, defect_label, risk_level, confidence, model_version, now))

            cur.executemany(upsert_sql, params)
            conn.commit()
            print(f"[batch_infer] 已使用 {model_version} 推理并幂等回写 {len(params)} 条记录至 ml_review_defects（model_prediction / review_analysis）。")
    finally:
        conn.close()


if __name__ == "__main__":
    main()
