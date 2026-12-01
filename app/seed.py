"""Script de inicialización idempotente (seed) para FitBook.

Crea las 5 sedes de gimnasio, 1 usuario administrador, 2 clientes de prueba
y al menos 20 clases dirigidas repartidas entre las 5 sedes.
"""

import asyncio
import logging
from datetime import UTC, datetime, timedelta

from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth import hash_password
from app.config import Settings, get_settings
from app.database import async_session_factory
from app.models import FitnessClass, Gym, User

logger = logging.getLogger(__name__)

GYMS_DATA = [
    {"name": "FitBook Centro", "slug": "centro", "address": "Gran Vía 42, Madrid"},
    {"name": "FitBook Norte", "slug": "norte", "address": "Paseo de la Castellana 180, Madrid"},
    {"name": "FitBook Sur", "slug": "sur", "address": "Av. de Andalucía 15, Madrid"},
    {"name": "FitBook Este", "slug": "este", "address": "Calle Alcalá 310, Madrid"},
    {"name": "FitBook Oeste", "slug": "oeste", "address": "Av. de Portugal 64, Madrid"},
]

CLASS_TEMPLATES = [
    ("Spinning Pro", "Laura Méndez", 45, 20, 9),
    ("Yoga Flow", "Sofía Navarro", 60, 15, 11),
    ("CrossFit WOD", "Marco Serrano", 60, 12, 17),
    ("Pilates Core", "Elena Torres", 50, 16, 19),
    ("HIIT Express", "Diego Vargas", 45, 5, 20),
]


async def seed_database(session: AsyncSession, settings: Settings) -> None:
    """Inserta datos iniciales de forma estrictamente idempotente."""
    # Serializar arranque multi-réplica en PostgreSQL con lock transaccional
    bind = session.get_bind()
    if bind is not None and bind.dialect.name == "postgresql":
        await session.execute(text("SELECT pg_advisory_xact_lock(70623201)"))

    # 1. Sedes (5 gimnasios)
    gyms_by_slug: dict[str, Gym] = {}
    existing_gyms_result = await session.execute(select(Gym))
    for gym in existing_gyms_result.scalars().all():
        gyms_by_slug[gym.slug] = gym

    for gym_item in GYMS_DATA:
        if gym_item["slug"] not in gyms_by_slug:
            gym = Gym(**gym_item)
            session.add(gym)
            await session.flush()
            gyms_by_slug[gym.slug] = gym

    # 2. Usuarios (1 admin + 2 clientes) usando contraseñas desde entorno
    users_to_ensure: list[tuple[str, str, str, str | None]] = [
        (settings.seed_admin_email, "Admin FitBook", "admin", settings.seed_admin_password),
        ("cliente1@fitbook.local", "Lucía Martínez", "client", settings.seed_client_password),
        ("cliente2@fitbook.local", "Carlos Gómez", "client", settings.seed_client_password),
    ]

    for email, full_name, role, raw_password in users_to_ensure:
        if not raw_password:
            logger.warning(
                "Contraseña de seed no definida en entorno para %s; se omite creación.",
                email,
            )
            continue
        existing_user = await session.scalar(select(User).where(User.email == email))
        if existing_user is None:
            session.add(
                User(
                    email=email,
                    full_name=full_name,
                    password_hash=hash_password(raw_password),
                    role=role,
                )
            )

    # 3. Al menos 20 clases repartidas entre las 5 sedes (5 por sede = 25 clases)
    existing_classes_count = len((await session.execute(select(FitnessClass.id))).scalars().all())
    if existing_classes_count == 0:
        base_day = datetime.now(UTC).replace(hour=0, minute=0, second=0, microsecond=0) + timedelta(
            days=1
        )
        for gym_index, gym_item in enumerate(GYMS_DATA):
            gym = gyms_by_slug[gym_item["slug"]]
            for class_index, (title, instructor, duration, capacity, hour) in enumerate(
                CLASS_TEMPLATES
            ):
                starts_at = base_day + timedelta(
                    days=(gym_index + class_index) % 3,
                    hours=hour,
                )
                # Variar levemente el aforo para tener clases pequeñas y grandes
                adjusted_capacity = max(4, capacity - (gym_index % 3) * 2)
                session.add(
                    FitnessClass(
                        gym_id=gym.id,
                        title=title,
                        instructor=instructor,
                        starts_at=starts_at,
                        duration_minutes=duration,
                        max_capacity=adjusted_capacity,
                    )
                )

    await session.commit()


async def main() -> None:
    """Punto de entrada CLI para ejecutar `python -m app.seed` manualmente."""
    logging.basicConfig(level=logging.INFO)
    settings = get_settings()
    if not settings.seed_admin_password or not settings.seed_client_password:
        raise RuntimeError(
            "Define SEED_ADMIN_PASSWORD y SEED_CLIENT_PASSWORD en las variables de entorno."
        )
    async with async_session_factory() as session:
        await seed_database(session, settings)
    logger.info("Seed de FitBook completado correctamente.")


if __name__ == "__main__":
    asyncio.run(main())
