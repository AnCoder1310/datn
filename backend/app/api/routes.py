import logging

from fastapi import APIRouter, HTTPException

from backend.app.agents.graph import agent
from backend.app.models.schemas import ChatRequest, ChatResponse

router = APIRouter()
logger = logging.getLogger(__name__)


@router.post("/chat", response_model=ChatResponse)
async def chat(request: ChatRequest) -> ChatResponse:
    """Chat với AI agent."""
    try:
        result = await agent.ainvoke({"query": request.message})
        return ChatResponse(
            response=result.get("response", ""),
            analysis=result.get("analysis", ""),
        )
    except Exception as exc:
        logger.warning("Legacy chat request failed (%s)", type(exc).__name__)
        raise HTTPException(status_code=500, detail="Dịch vụ chat tạm thời không khả dụng.") from None


@router.get("/status")
async def agent_status():
    """Kiểm tra trạng thái agent."""
    return {"status": "ready", "agent": "LangGraph Agent v1.0"}
