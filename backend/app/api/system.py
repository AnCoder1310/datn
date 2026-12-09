from fastapi import APIRouter, HTTPException, Request

from backend.app.agents.copilot.runtime import bounded_io
from backend.app.config import get_settings

router = APIRouter()


@router.get("/health")
async def health():
    return {"status": "ok", "env": get_settings().app_env}


@router.get("/ready")
async def ready(request: Request):
    try:
        await bounded_io(request.app.state.copilot_readiness, 20)
    except Exception as exc:
        raise HTTPException(status_code=503, detail="Kho tri thức Copilot chưa sẵn sàng. Vui lòng thử lại sau.") from exc
    return {"status": "ready"}
