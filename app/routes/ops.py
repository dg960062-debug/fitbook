"""Endpoints operativos y de observabilidad (/health)."""

from fastapi import APIRouter, Depends, Request
from fastapi.responses import JSONResponse
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import Settings, get_settings
from app.database import get_db

router = APIRouter(tags=["observability"])


@router.get("/health")
async def health_check(
    request: Request,
    db: AsyncSession = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> JSONResponse:
    """Verifica activamente PostgreSQL (SELECT 1) y Redis (PING)."""
    db_status = "down"
    redis_status = "down"

    try:
        await db.execute(text("SELECT 1"))
        db_status = "up"
    except Exception:
        db_status = "down"

    try:
        redis_client = request.app.state.redis
        pong = await redis_client.ping()
        if pong:
            redis_status = "up"
    except Exception:
        redis_status = "down"

    all_ok = db_status == "up" and redis_status == "up"
    status_code = 200 if all_ok else 503
    return JSONResponse(
        status_code=status_code,
        content={
            "status": "ok" if all_ok else "degraded",
            "instance": settings.instance_name,
            "db": db_status,
            "redis": redis_status,
        },
    )
