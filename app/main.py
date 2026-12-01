"""Punto de entrada de la aplicación FastAPI FitBook."""

import logging
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import HTMLResponse, JSONResponse
from prometheus_fastapi_instrumentator import Instrumentator
from redis.asyncio import Redis
from uvicorn.middleware.proxy_headers import ProxyHeadersMiddleware

# Importar métricas personalizadas para registrarlas antes de exponer /metrics
import app.metrics  # noqa: F401
from app.config import get_settings
from app.database import async_session_factory, engine
from app.models import Base
from app.routes import admin, auth, bookings, ops, pages
from app.seed import seed_database
from app.templating import render_template

logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncGenerator[None, None]:
    """Gestiona conexiones a Redis/PostgreSQL y el seed idempotente al arranque."""
    settings = get_settings()

    app.state.redis = Redis.from_url(
        settings.redis_url,
        max_connections=settings.redis_max_connections,
        decode_responses=True,
    )

    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    if settings.seed_on_startup:
        try:
            async with async_session_factory() as session:
                await seed_database(session, settings)
        except Exception:
            logger.exception("Error ejecutando el seed inicial al arranque.")

    try:
        yield
    finally:
        await app.state.redis.aclose()
        await engine.dispose()


def create_app() -> FastAPI:
    """Factoría principal de la aplicación FastAPI."""
    app = FastAPI(
        title="FitBook",
        description="Plataforma de reservas de alta concurrencia para cadena de gimnasios",
        version="1.0.0",
        lifespan=lifespan,
    )

    # Respetar X-Forwarded-Proto y X-Forwarded-For detrás de HAProxy / Cloudflare Tunnel
    app.add_middleware(ProxyHeadersMiddleware, trusted_hosts="*")

    Instrumentator(
        should_group_status_codes=False,
        should_ignore_untemplated=True,
        excluded_handlers=["/metrics"],
    ).instrument(app).expose(app, endpoint="/metrics", include_in_schema=True)

    @app.exception_handler(HTTPException)
    async def http_exception_handler(
        request: Request,
        exc: HTTPException,
    ) -> JSONResponse | HTMLResponse:
        if exc.status_code == 401 and request.headers.get("HX-Request") == "true":
            return HTMLResponse(
                content="",
                status_code=401,
                headers={"HX-Redirect": "/login"},
            )
        accept = request.headers.get("accept", "")
        if "text/html" in accept and not request.url.path.startswith("/health"):
            return render_template(
                request,
                "error.html",
                context={"status_code": exc.status_code, "detail": exc.detail},
                status_code=exc.status_code,
            )
        return JSONResponse(status_code=exc.status_code, content={"detail": exc.detail})

    app.include_router(ops.router)
    app.include_router(auth.router)
    app.include_router(pages.router)
    app.include_router(bookings.router)
    app.include_router(admin.router)
    return app


app = create_app()
