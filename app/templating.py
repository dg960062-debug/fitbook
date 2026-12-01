"""Configuración compartida de plantillas Jinja2 para FitBook."""

from datetime import datetime
from pathlib import Path
from typing import Any

from fastapi import Request
from fastapi.responses import HTMLResponse
from fastapi.templating import Jinja2Templates

from app.auth import SessionUser
from app.config import get_settings

TEMPLATES_DIR = Path(__file__).resolve().parent / "templates"
templates = Jinja2Templates(directory=str(TEMPLATES_DIR))


def format_datetime_es(value: datetime | None) -> str:
    """Formatea una fecha/hora en formato legible DD/MM/YYYY HH:MM."""
    if value is None:
        return ""
    return value.strftime("%d/%m/%Y %H:%M")


def format_datetime_input(value: datetime | None) -> str:
    """Formatea una fecha/hora para inputs HTML datetime-local."""
    if value is None:
        return ""
    return value.strftime("%Y-%m-%dT%H:%M")


templates.env.filters["datetime_es"] = format_datetime_es
templates.env.filters["datetime_input"] = format_datetime_input


def render_template(
    request: Request,
    template_name: str,
    context: dict[str, Any] | None = None,
    current_user: SessionUser | None = None,
    status_code: int = 200,
) -> HTMLResponse:
    """Renderiza una plantilla inyectando contexto global (instancia y usuario)."""
    settings = get_settings()
    ctx: dict[str, Any] = {
        "instance_name": settings.instance_name,
        "app_env": settings.app_env,
        "current_user": current_user,
    }
    if context:
        ctx.update(context)
    return templates.TemplateResponse(
        request=request,
        name=template_name,
        context=ctx,
        status_code=status_code,
    )
