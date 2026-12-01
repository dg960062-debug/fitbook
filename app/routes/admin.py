"""Panel de administración (/admin) exclusivo para usuarios con rol admin."""

from datetime import UTC, datetime

from fastapi import APIRouter, Depends, Form, HTTPException, Request, Response, status
from fastapi.responses import HTMLResponse, RedirectResponse
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth import SessionUser, require_admin
from app.database import get_db
from app.models import Booking, FitnessClass, Gym, User
from app.services import fetch_class_cards, fetch_gyms
from app.templating import render_template

router = APIRouter(prefix="/admin", tags=["admin"])


def _parse_datetime_utc(raw_dt: str) -> datetime:
    parsed = datetime.fromisoformat(raw_dt)
    if parsed.tzinfo is None:
        return parsed.replace(tzinfo=UTC)
    return parsed.astimezone(UTC)


@router.get("", response_class=HTMLResponse)
async def admin_dashboard(
    request: Request,
    error: str | None = None,
    success: str | None = None,
    db: AsyncSession = Depends(get_db),
    current_user: SessionUser = Depends(require_admin),
) -> HTMLResponse:
    """Dashboard de administración con CRUD de clases y consulta de asistentes."""
    gyms = await fetch_gyms(db)
    classes = await fetch_class_cards(db)
    return render_template(
        request,
        "admin.html",
        context={
            "gyms": gyms,
            "classes": classes,
            "error": error,
            "success": success,
        },
        current_user=current_user,
    )


@router.post("/classes")
async def create_class(
    gym_id: int = Form(...),
    title: str = Form(...),
    instructor: str = Form(...),
    starts_at: str = Form(...),
    duration_minutes: int = Form(default=60),
    max_capacity: int = Form(...),
    db: AsyncSession = Depends(get_db),
    _admin: SessionUser = Depends(require_admin),
) -> Response:
    """Crea una nueva clase dirigida en una sede."""
    gym = await db.get(Gym, gym_id)
    if gym is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Sede no encontrada.")

    if max_capacity <= 0 or duration_minutes <= 0:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="El aforo y la duración deben ser mayores que 0.",
        )

    try:
        parsed_starts_at = _parse_datetime_utc(starts_at)
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="Formato de fecha/hora inválido.",
        ) from exc

    new_class = FitnessClass(
        gym_id=gym_id,
        title=title.strip(),
        instructor=instructor.strip(),
        starts_at=parsed_starts_at,
        duration_minutes=duration_minutes,
        max_capacity=max_capacity,
    )
    db.add(new_class)
    await db.commit()
    return RedirectResponse(
        url="/admin?success=Clase+creada+correctamente",
        status_code=status.HTTP_303_SEE_OTHER,
    )


@router.post("/classes/{class_id}/edit")
async def update_class(
    class_id: int,
    title: str = Form(...),
    instructor: str = Form(...),
    starts_at: str = Form(...),
    duration_minutes: int = Form(default=60),
    max_capacity: int = Form(...),
    db: AsyncSession = Depends(get_db),
    _admin: SessionUser = Depends(require_admin),
) -> Response:
    """Actualiza horario, instructor, duración o aforo de una clase."""
    fitness_class = await db.get(FitnessClass, class_id)
    if fitness_class is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Clase no encontrada.")

    if max_capacity <= 0 or duration_minutes <= 0:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="El aforo y la duración deben ser mayores que 0.",
        )

    current_bookings = (
        await db.scalar(select(func.count(Booking.id)).where(Booking.class_id == class_id))
    ) or 0
    if max_capacity < int(current_bookings):
        return RedirectResponse(
            url=(
                f"/admin?error=No+se+puede+reducir+el+aforo+por+debajo+de+"
                f"las+{int(current_bookings)}+reservas+actuales"
            ),
            status_code=status.HTTP_303_SEE_OTHER,
        )

    try:
        parsed_starts_at = _parse_datetime_utc(starts_at)
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="Formato de fecha/hora inválido.",
        ) from exc

    fitness_class.title = title.strip()
    fitness_class.instructor = instructor.strip()
    fitness_class.starts_at = parsed_starts_at
    fitness_class.duration_minutes = duration_minutes
    fitness_class.max_capacity = max_capacity
    await db.commit()
    return RedirectResponse(
        url="/admin?success=Clase+actualizada+correctamente",
        status_code=status.HTTP_303_SEE_OTHER,
    )


@router.post("/classes/{class_id}/delete")
async def delete_class(
    class_id: int,
    db: AsyncSession = Depends(get_db),
    _admin: SessionUser = Depends(require_admin),
) -> Response:
    """Elimina una clase dirigida y sus reservas asociadas."""
    fitness_class = await db.get(FitnessClass, class_id)
    if fitness_class is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Clase no encontrada.")

    await db.delete(fitness_class)
    await db.commit()
    return RedirectResponse(
        url="/admin?success=Clase+eliminada+correctamente",
        status_code=status.HTTP_303_SEE_OTHER,
    )


@router.get("/classes/{class_id}/attendees", response_class=HTMLResponse)
async def class_attendees(
    request: Request,
    class_id: int,
    db: AsyncSession = Depends(get_db),
    current_user: SessionUser = Depends(require_admin),
) -> HTMLResponse:
    """Devuelve la tabla de asistentes reservados para una clase concreta."""
    fitness_class = await db.get(FitnessClass, class_id)
    if fitness_class is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Clase no encontrada.")

    rows = (
        await db.execute(
            select(User.full_name, User.email, Booking.created_at)
            .join(Booking, Booking.user_id == User.id)
            .where(Booking.class_id == class_id)
            .order_by(Booking.created_at.asc())
        )
    ).all()

    attendees = [
        {"full_name": full_name, "email": email, "booked_at": created_at}
        for full_name, email, created_at in rows
    ]
    return render_template(
        request,
        "partials/admin_attendees.html",
        context={
            "fitness_class": fitness_class,
            "attendees": attendees,
        },
        current_user=current_user,
    )
