"""Rutas de reserva y cancelación con control estricto de concurrencia."""

from fastapi import APIRouter, Depends, Form, HTTPException, Request, Response, status
from fastapi.responses import HTMLResponse, JSONResponse
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.auth import SessionUser, require_user
from app.database import get_db
from app.metrics import fitbook_bookings_total
from app.models import Booking, FitnessClass
from app.services import build_class_card
from app.templating import render_template

router = APIRouter(tags=["bookings"])


def _is_htmx(request: Request) -> bool:
    return request.headers.get("HX-Request") == "true"


@router.post("/classes/{class_id}/book")
async def book_class(
    request: Request,
    class_id: int,
    db: AsyncSession = Depends(get_db),
    current_user: SessionUser = Depends(require_user),
) -> Response:
    """Reserva plaza dentro de una transacción con bloqueo pesimista SELECT ... FOR UPDATE."""
    stmt = (
        select(FitnessClass)
        .options(selectinload(FitnessClass.gym))
        .where(FitnessClass.id == class_id)
        .with_for_update()
    )
    fitness_class = await db.scalar(stmt)
    if fitness_class is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Clase no encontrada.",
        )

    existing_booking_id = await db.scalar(
        select(Booking.id).where(
            Booking.user_id == current_user.id,
            Booking.class_id == class_id,
        )
    )
    booked_count = (
        await db.scalar(select(func.count(Booking.id)).where(Booking.class_id == class_id))
    ) or 0

    if existing_booking_id is not None:
        card = build_class_card(fitness_class, fitness_class.gym, int(booked_count), True)
        if _is_htmx(request):
            return render_template(
                request,
                "partials/class_card.html",
                context={
                    "item": card,
                    "card_error": "Ya tienes una reserva en esta clase.",
                },
                current_user=current_user,
                status_code=status.HTTP_409_CONFLICT,
            )
        return JSONResponse(
            status_code=status.HTTP_409_CONFLICT,
            content={"detail": "Ya tienes una reserva en esta clase."},
        )

    if int(booked_count) >= fitness_class.max_capacity:
        fitbook_bookings_total.labels(action="rejected_full").inc()
        card = build_class_card(fitness_class, fitness_class.gym, int(booked_count), False)
        if _is_htmx(request):
            return render_template(
                request,
                "partials/class_card.html",
                context={
                    "item": card,
                    "card_error": "Clase completa: no quedan plazas disponibles.",
                },
                current_user=current_user,
                status_code=status.HTTP_409_CONFLICT,
            )
        return JSONResponse(
            status_code=status.HTTP_409_CONFLICT,
            content={"detail": "Clase completa: no quedan plazas disponibles."},
        )

    booking = Booking(user_id=current_user.id, class_id=class_id)
    db.add(booking)
    try:
        await db.commit()
    except IntegrityError:
        await db.rollback()
        card = build_class_card(fitness_class, fitness_class.gym, int(booked_count), True)
        if _is_htmx(request):
            return render_template(
                request,
                "partials/class_card.html",
                context={
                    "item": card,
                    "card_error": "Reserva duplicada detectada.",
                },
                current_user=current_user,
                status_code=status.HTTP_409_CONFLICT,
            )
        return JSONResponse(
            status_code=status.HTTP_409_CONFLICT,
            content={"detail": "Reserva duplicada detectada."},
        )

    fitbook_bookings_total.labels(action="created").inc()
    new_booked_count = int(booked_count) + 1
    card = build_class_card(fitness_class, fitness_class.gym, new_booked_count, True)

    if _is_htmx(request):
        return render_template(
            request,
            "partials/class_card.html",
            context={
                "item": card,
                "card_success": "¡Plaza reservada con éxito!",
            },
            current_user=current_user,
            status_code=status.HTTP_201_CREATED,
        )

    return JSONResponse(
        status_code=status.HTTP_201_CREATED,
        content={
            "status": "created",
            "class_id": class_id,
            "spots_left": card.spots_left,
        },
    )


@router.post("/classes/{class_id}/cancel")
async def cancel_booking(
    request: Request,
    class_id: int,
    source: str = Form(default="catalog"),
    db: AsyncSession = Depends(get_db),
    current_user: SessionUser = Depends(require_user),
) -> Response:
    """Cancela la reserva del usuario autenticado para la clase indicada."""
    fitness_class = await db.scalar(
        select(FitnessClass)
        .options(selectinload(FitnessClass.gym))
        .where(FitnessClass.id == class_id)
        .with_for_update()
    )
    if fitness_class is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Clase no encontrada.",
        )

    booking = await db.scalar(
        select(Booking).where(
            Booking.user_id == current_user.id,
            Booking.class_id == class_id,
        )
    )
    if booking is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="No tienes ninguna reserva activa en esta clase.",
        )

    await db.delete(booking)
    await db.commit()
    fitbook_bookings_total.labels(action="cancelled").inc()

    if _is_htmx(request):
        if source == "my_bookings":
            return HTMLResponse(content="", status_code=status.HTTP_200_OK)
        booked_count = (
            await db.scalar(select(func.count(Booking.id)).where(Booking.class_id == class_id))
        ) or 0
        card = build_class_card(fitness_class, fitness_class.gym, int(booked_count), False)
        return render_template(
            request,
            "partials/class_card.html",
            context={
                "item": card,
                "card_success": "Reserva cancelada.",
            },
            current_user=current_user,
            status_code=status.HTTP_200_OK,
        )

    return JSONResponse(
        status_code=status.HTTP_200_OK,
        content={"status": "cancelled", "class_id": class_id},
    )
