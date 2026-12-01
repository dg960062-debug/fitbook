"""Rutas públicas y de usuario para el catálogo de clases y Mis Reservas."""

from fastapi import APIRouter, Depends, Query, Request, Response, status
from fastapi.responses import HTMLResponse, RedirectResponse
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth import SessionUser, get_current_user_optional
from app.database import get_db
from app.services import fetch_class_cards, fetch_gyms
from app.templating import render_template

router = APIRouter(tags=["pages"])


@router.get("/", response_class=HTMLResponse)
async def catalog_page(
    request: Request,
    gym_id: int | None = Query(default=None),
    db: AsyncSession = Depends(get_db),
    current_user: SessionUser | None = Depends(get_current_user_optional),
) -> HTMLResponse:
    """Página principal con filtro por sede y catálogo de clases en tiempo real."""
    gyms = await fetch_gyms(db)
    classes = await fetch_class_cards(
        db,
        gym_id=gym_id,
        user_id=current_user.id if current_user else None,
    )
    context = {
        "gyms": gyms,
        "classes": classes,
        "selected_gym_id": gym_id,
    }
    if request.headers.get("HX-Request") == "true":
        return render_template(
            request,
            "partials/class_list.html",
            context=context,
            current_user=current_user,
        )
    return render_template(
        request,
        "index.html",
        context=context,
        current_user=current_user,
    )


@router.get("/my-bookings", response_class=HTMLResponse)
async def my_bookings_page(
    request: Request,
    db: AsyncSession = Depends(get_db),
    current_user: SessionUser | None = Depends(get_current_user_optional),
) -> Response:
    """Vista personal de reservas confirmadas del usuario autenticado."""
    if current_user is None:
        return RedirectResponse(url="/login", status_code=status.HTTP_303_SEE_OTHER)

    classes = await fetch_class_cards(
        db,
        user_id=current_user.id,
        only_user_bookings=True,
    )
    return render_template(
        request,
        "my_bookings.html",
        context={"classes": classes},
        current_user=current_user,
    )
