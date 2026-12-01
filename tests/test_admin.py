"""Tests de protección por rol y CRUD del panel de administración (/admin)."""

import os

from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.models import FitnessClass, Gym


async def _login_as(client: AsyncClient, email: str, password: str) -> None:
    res = await client.post(
        "/login",
        data={"email": email, "password": password},
        follow_redirects=False,
    )
    assert res.status_code == 303


async def test_admin_requires_authentication_and_admin_role(client: AsyncClient) -> None:
    """Un usuario no autenticado recibe 401 y un cliente normal recibe 403 en /admin."""
    anon_res = await client.get("/admin", follow_redirects=False)
    assert anon_res.status_code == 401

    await _login_as(client, "cliente1@fitbook.local", os.environ["SEED_CLIENT_PASSWORD"])

    client_get = await client.get("/admin", follow_redirects=False)
    assert client_get.status_code == 403

    client_post = await client.post(
        "/admin/classes",
        data={
            "gym_id": "1",
            "title": "Hack Class",
            "instructor": "Nadie",
            "starts_at": "2026-12-10T10:00",
            "duration_minutes": "60",
            "max_capacity": "10",
        },
        follow_redirects=False,
    )
    assert client_post.status_code == 403


async def test_admin_crud_and_attendees_view(
    client: AsyncClient,
    test_db_session_factory: async_sessionmaker[AsyncSession],
) -> None:
    """Un admin puede crear, editar, consultar asistentes y eliminar clases."""
    await _login_as(client, "admin@fitbook.local", os.environ["SEED_ADMIN_PASSWORD"])

    dashboard = await client.get("/admin")
    assert dashboard.status_code == 200
    assert "Panel de Administración" in dashboard.text

    async with test_db_session_factory() as session:
        gym = await session.scalar(select(Gym).order_by(Gym.id))
        assert gym is not None
        gym_id = gym.id

    # Crear clase
    create_res = await client.post(
        "/admin/classes",
        data={
            "gym_id": str(gym_id),
            "title": "Boxeo Avanzado",
            "instructor": "Raúl Peña",
            "starts_at": "2026-12-15T18:00",
            "duration_minutes": "55",
            "max_capacity": "8",
        },
        follow_redirects=False,
    )
    assert create_res.status_code == 303

    async with test_db_session_factory() as session:
        created = await session.scalar(
            select(FitnessClass).where(FitnessClass.title == "Boxeo Avanzado")
        )
        assert created is not None
        class_id = created.id

    # Editar clase
    edit_res = await client.post(
        f"/admin/classes/{class_id}/edit",
        data={
            "title": "Boxeo Pro",
            "instructor": "Raúl Peña",
            "starts_at": "2026-12-15T19:00",
            "duration_minutes": "60",
            "max_capacity": "12",
        },
        follow_redirects=False,
    )
    assert edit_res.status_code == 303

    async with test_db_session_factory() as session:
        updated = await session.get(FitnessClass, class_id)
        assert updated is not None
        assert updated.title == "Boxeo Pro"
        assert updated.max_capacity == 12

    # Ver asistentes
    attendees_res = await client.get(f"/admin/classes/{class_id}/attendees")
    assert attendees_res.status_code == 200
    assert "Boxeo Pro" in attendees_res.text

    # Eliminar clase
    delete_res = await client.post(f"/admin/classes/{class_id}/delete", follow_redirects=False)
    assert delete_res.status_code == 303

    async with test_db_session_factory() as session:
        deleted = await session.get(FitnessClass, class_id)
        assert deleted is None
