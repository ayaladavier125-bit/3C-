from fastapi import APIRouter, Body, HTTPException
from typing import Optional

from app.schemas.api_schemas import (
    ForecastRetrainRequest,
    ForecastRetrainResponse,
    ReviewAnalyzeRequest,
    ReviewAnalyzeResponse,
)
from app.services.ml_inference_service import (
    analyze_review_onnx,
    get_ml_status,
    trigger_forecast_retrain,
)

router = APIRouter(prefix="/ml", tags=["Phase 3: ML 模型推理与重训"])


@router.get("/status", summary="获取 ABSA ONNX 与时序预测模型产物及实验指标状态")
def read_ml_status():
    return get_ml_status()


@router.post("/analyze-review", response_model=ReviewAnalyzeResponse, summary="使用 ONNX 毫秒级分析单条英文 3C 评论缺陷与情感")
def post_analyze_review(payload: ReviewAnalyzeRequest):
    try:
        return analyze_review_onnx(payload.review_text, rating=payload.rating)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"ONNX 推理异常: {exc}") from exc


@router.post("/retrain-forecast", response_model=ForecastRetrainResponse, summary="触发基于 BYOD seller_join 真实销量的轻量 GRU+Attention 重训")
def post_retrain_forecast(payload: Optional[ForecastRetrainRequest] = Body(default=None)):
    req = payload or ForecastRetrainRequest()
    return trigger_forecast_retrain(sku_ids=req.sku_ids)
