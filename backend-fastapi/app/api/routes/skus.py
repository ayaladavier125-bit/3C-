from typing import Optional
from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.schemas.api_schemas import SkuDetailResponse, SkuListResponse
from app.services.sku_service import get_sku_detail, list_skus

router = APIRouter(prefix="/skus", tags=["3C 商品管理"])


@router.get("", response_model=SkuListResponse, summary="分页查询 3C SKU 列表")
def read_skus(
    category: Optional[str] = Query(None, description="商品类目代码"),
    status: Optional[str] = Query(None, description="active 或 inactive"),
    keyword: Optional[str] = Query(None, description="按 SKU/标题/父 ASIN 模糊检索"),
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    db: Session = Depends(get_db),
):
    return list_skus(db, category=category, status=status, keyword=keyword, page=page, page_size=page_size)


@router.get("/{sku_id}", response_model=SkuDetailResponse, summary="获取单品完整经营详情与竞品/评论证据")
def read_sku_detail(sku_id: str, db: Session = Depends(get_db)):
    detail = get_sku_detail(db, sku_id)
    if not detail:
        raise HTTPException(status_code=404, detail=f"未找到商品 {sku_id}")
    return detail
