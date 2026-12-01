"""Servicios de consulta compartidos para el catálogo de clases y reservas."""

from dataclasses import dataclass
from datetime import datetime

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Booking, FitnessClass, Gym


@dataclass(slots=True)
class ClassCardView:
    """Vista enriquecida de una clase dirigida con plazas en tiempo real."""

    id: int
    gym_id: int
    gym_name: str
    gym_slug: str
    title: str
    instructor: str
    starts_at: datetime
    duration_minutes: int
    max_capacity: int
    booked_count: int
    is_booked: bool

    @property
    def spots_left(self) -> int:
        """Calcula las plazas libres asegurando mínimo 0."""
        return max(0, self.max_capacity - self.booked_count)


async def fetch_gyms(db: AsyncSession) -> list[Gym]:
    """Devuelve todas las sedes ordenadas por ID."""
    result = await db.execute(select(Gym).order_by(Gym.id))
    return list(result.scalars().all())


async def fetch_class_cards(
    db: AsyncSession,
    *,
    gym_id: int | None = None,
    user_id: int | None = None,
    only_user_bookings: bool = False,
) -> list[ClassCardView]:
    """Obtiene el listado de clases con conteo de reservas en tiempo real."""
    booking_counts_subq = (
        select(
            Booking.class_id.label("class_id"),
            func.count(Booking.id).label("booked_count"),
        )
        .group_by(Booking.class_id)
        .subquery()
    )

    stmt = (
        select(
            FitnessClass,
            Gym,
            func.coalesce(booking_counts_subq.c.booked_count, 0).label("booked_count"),
        )
        .join(Gym, FitnessClass.gym_id == Gym.id)
        .outerjoin(booking_counts_subq, FitnessClass.id == booking_counts_subq.c.class_id)
        .order_by(FitnessClass.starts_at.asc(), FitnessClass.id.asc())
    )

    if gym_id is not None:
        stmt = stmt.where(FitnessClass.gym_id == gym_id)

    user_booked_ids: set[int] = set()
    if user_id is not None:
        booked_rows = await db.execute(select(Booking.class_id).where(Booking.user_id == user_id))
        user_booked_ids = set(booked_rows.scalars().all())

    if only_user_bookings:
        if not user_booked_ids:
            return []
        stmt = stmt.where(FitnessClass.id.in_(user_booked_ids))

    rows = (await db.execute(stmt)).all()
    return [
        ClassCardView(
            id=fitness_class.id,
            gym_id=gym.id,
            gym_name=gym.name,
            gym_slug=gym.slug,
            title=fitness_class.title,
            instructor=fitness_class.instructor,
            starts_at=fitness_class.starts_at,
            duration_minutes=fitness_class.duration_minutes,
            max_capacity=fitness_class.max_capacity,
            booked_count=int(booked_count),
            is_booked=fitness_class.id in user_booked_ids,
        )
        for fitness_class, gym, booked_count in rows
    ]


def build_class_card(
    fitness_class: FitnessClass,
    gym: Gym,
    booked_count: int,
    is_booked: bool,
) -> ClassCardView:
    """Construye un ClassCardView a partir de entidades cargadas."""
    return ClassCardView(
        id=fitness_class.id,
        gym_id=gym.id,
        gym_name=gym.name,
        gym_slug=gym.slug,
        title=fitness_class.title,
        instructor=fitness_class.instructor,
        starts_at=fitness_class.starts_at,
        duration_minutes=fitness_class.duration_minutes,
        max_capacity=fitness_class.max_capacity,
        booked_count=booked_count,
        is_booked=is_booked,
    )
