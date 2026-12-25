from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.schemas.api_schemas import (
    AlertDiagnosisResponse,
    CopilotChatRequest,
    CopilotChatResponse,
    CopilotToolSpec,
)
from app.services.copilot_service import (
    chat_with_copilot,
    diagnose_alert,
    list_controlled_tools,
)

router = APIRouter(prefix="/copilot", tags=["FDE AI 经营决策副驾驶"])


@router.get("/tools", response_model=list[CopilotToolSpec], summary="查看已注册的 6 个受控查询与建单工具")
def read_copilot_tools():
    return list_controlled_tools()


@router.post("/diagnose-alert/{alert_id}", response_model=AlertDiagnosisResponse, summary="针对指定实时告警执行一键根因诊断")
def post_diagnose_alert(alert_id: str, db: Session = Depends(get_db)):
    return diagnose_alert(db, alert_id)


@router.post("/chat", response_model=CopilotChatResponse, summary="与 AI 经营决策副驾驶进行受控数据对话（支持 OpenAI 兼容多轮 Tool Calling 与自动降级）")
async def post_copilot_chat(payload: CopilotChatRequest, db: Session = Depends(get_db)):
    return await chat_with_copilot(db, payload)
