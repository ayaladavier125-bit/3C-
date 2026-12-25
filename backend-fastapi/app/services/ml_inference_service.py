from __future__ import annotations

import json
import logging
from pathlib import Path
import re
import shutil
import subprocess
import time
from typing import Any, Optional

import numpy as np

from app.core.constants import DEFECT_LABELS
from app.schemas.api_schemas import ForecastRetrainResponse, ReviewAnalyzeResponse

logger = logging.getLogger(__name__)

PROJECT_ROOT = Path(__file__).resolve().parents[3]
ABSA_ARTIFACTS_DIR = PROJECT_ROOT / "ml-pytorch" / "artifacts" / "absa"
FORECAST_ARTIFACTS_DIR = PROJECT_ROOT / "ml-pytorch" / "artifacts" / "forecast"
RETRAIN_SCRIPT = PROJECT_ROOT / "ml-pytorch" / "forecast" / "retrain_from_mysql.py"

_onnx_session: Any = None
_label_map: Optional[dict[str, Any]] = None


def _softmax(x: np.ndarray) -> np.ndarray:
    e = np.exp(x - np.max(x, axis=-1, keepdims=True))
    return e / np.sum(e, axis=-1, keepdims=True)


def _load_absa_runtime() -> tuple[Any, dict[str, Any]]:
    global _onnx_session, _label_map
    if _onnx_session is not None and _label_map is not None:
        return _onnx_session, _label_map

    onnx_path = ABSA_ARTIFACTS_DIR / "absa_model.onnx"
    label_map_path = ABSA_ARTIFACTS_DIR / "label_map.json"
    if not onnx_path.exists() or not label_map_path.exists():
        raise FileNotFoundError(
            f"未找到 ABSA ONNX 产物（{onnx_path}），请先运行: python ml-pytorch/absa/train_and_export.py"
        )

    import onnxruntime as ort

    _label_map = json.loads(label_map_path.read_text(encoding="utf-8"))
    _onnx_session = ort.InferenceSession(str(onnx_path), providers=["CPUExecutionProvider"])
    logger.info("已懒加载 ABSA ONNX 模型: %s", _label_map.get("model_version"))
    return _onnx_session, _label_map


def _encode_single(text: str, vocab: dict[str, int], max_len: int) -> tuple[np.ndarray, np.ndarray]:
    ids = np.zeros((1, max_len), dtype=np.int64)
    masks = np.zeros((1, max_len), dtype=np.float32)
    unk = vocab.get("[UNK]", 1)
    toks = re.findall(r"[a-z0-9]+", (text or "").lower())[:max_len]
    for j, tok in enumerate(toks):
        ids[0, j] = vocab.get(tok, unk)
        masks[0, j] = 1.0
    return ids, masks


def _compute_risk_level(defect_label: str, sentiment: str, rating: Optional[int]) -> str:
    if defect_label == "positive_praise" or sentiment == "positive":
        return "low"
    if defect_label in {"heating_safety", "packaging_damage"}:
        return "high"
    if defect_label == "battery_power" and (rating is None or rating <= 2):
        return "high"
    if sentiment == "negative" or (rating is not None and rating <= 2):
        return "medium"
    return "low"


def analyze_review_onnx(review_text: str, rating: Optional[int] = None) -> ReviewAnalyzeResponse:
    t0 = time.perf_counter()
    session, label_map = _load_absa_runtime()
    vocab = label_map["vocab"]
    max_len = int(label_map["max_seq_len"])
    defect_classes: list[str] = label_map["defect_classes"]
    sent_classes: list[str] = label_map["sentiment_classes"]
    model_version: str = label_map["model_version"]

    ids, masks = _encode_single(review_text, vocab, max_len)
    d_logits, s_logits = session.run(None, {"input_ids": ids, "attention_mask": masks})
    d_probs = _softmax(d_logits)[0]
    s_probs = _softmax(s_logits)[0]

    d_idx = int(np.argmax(d_probs))
    s_idx = int(np.argmax(s_probs))
    defect_label = defect_classes[d_idx]
    sentiment = sent_classes[s_idx]
    risk_level = _compute_risk_level(defect_label, sentiment, rating)
    latency_ms = round((time.perf_counter() - t0) * 1000.0, 2)

    return ReviewAnalyzeResponse(
        defect_label=defect_label,
        defect_name_zh=DEFECT_LABELS.get(defect_label, defect_label),
        sentiment=sentiment,  # type: ignore[arg-type]
        risk_level=risk_level,  # type: ignore[arg-type]
        confidence=round(float(d_probs[d_idx]), 6),
        sentiment_confidence=round(float(s_probs[s_idx]), 6),
        model_version=model_version,
        attribution_source="model_prediction",
        latency_ms=latency_ms,
    )


def _find_training_python() -> str:
    """优先寻找预装 PyTorch 的全局 Python 3.12（避免把数 GB PyTorch 装进 .venv）。"""
    candidates = [
        r"C:\Users\36886\AppData\Local\Programs\Python\Python312\python.exe",
        shutil.which("python") or "",
        shutil.which("python3") or "",
    ]
    for path in candidates:
        if path and Path(path).exists():
            return path
    return "python"


def trigger_forecast_retrain(sku_ids: Optional[list[str]] = None) -> ForecastRetrainResponse:
    if not RETRAIN_SCRIPT.exists():
        return ForecastRetrainResponse(
            status="failed",
            message=f"未找到重训脚本: {RETRAIN_SCRIPT}",
        )

    py_bin = _find_training_python()
    cmd = [py_bin, str(RETRAIN_SCRIPT)]
    if sku_ids:
        cleaned = ",".join(s.strip() for s in sku_ids if s.strip())
        if cleaned:
            cmd.extend(["--skus", cleaned])

    try:
        proc = subprocess.run(
            cmd,
            cwd=str(PROJECT_ROOT),
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=180,
        )
    except subprocess.TimeoutExpired:
        return ForecastRetrainResponse(
            status="failed",
            message="本地 CPU 重训超时（>180s），请缩小 SKU 范围后重试。",
        )
    except Exception as exc:
        return ForecastRetrainResponse(
            status="failed",
            message=f"启动重训进程失败: {exc}",
        )

    if proc.returncode != 0:
        err_tail = (proc.stderr or proc.stdout or "")[-400:].strip()
        logger.warning("重训脚本返回非 0 (%d): %s", proc.returncode, err_tail)
        return ForecastRetrainResponse(
            status="failed",
            message=f"重训执行失败：{err_tail}",
        )

    last_line = next(
        (ln.strip() for ln in reversed(proc.stdout.splitlines()) if ln.strip().startswith("{")),
        "",
    )
    if not last_line:
        return ForecastRetrainResponse(
            status="failed",
            message="重训脚本未返回结构化 JSON 结果。",
        )

    try:
        data = json.loads(last_line)
        return ForecastRetrainResponse(**data)
    except Exception as exc:
        return ForecastRetrainResponse(
            status="failed",
            message=f"解析重训报告失败: {exc}",
        )


def get_ml_status() -> dict[str, Any]:
    absa_metrics_path = ABSA_ARTIFACTS_DIR / "metrics.json"
    fc_bench_path = FORECAST_ARTIFACTS_DIR / "benchmark_metrics.json"
    last_retrain_path = FORECAST_ARTIFACTS_DIR / "last_retrain_report.json"

    return {
        "absa_onnx_ready": (ABSA_ARTIFACTS_DIR / "absa_model.onnx").exists(),
        "absa_metrics": json.loads(absa_metrics_path.read_text(encoding="utf-8"))
        if absa_metrics_path.exists()
        else None,
        "forecast_benchmark": json.loads(fc_bench_path.read_text(encoding="utf-8"))
        if fc_bench_path.exists()
        else None,
        "last_retrain_report": json.loads(last_retrain_path.read_text(encoding="utf-8"))
        if last_retrain_path.exists()
        else None,
    }
