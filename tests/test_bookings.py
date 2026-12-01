"""Tests de reservas, cancelación y control estricto de sobreventa (HTTP 409)."""

import os
from datetime import UTC, datetime, timedelta

from httpx import ASGITransport, AsyncClient
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.models import Booking, FitnessClass, Gym


async def _login(client: AsyncClient, email: str, password: str) -> None:
    res = await client.post(
        "/login",
        data={"email": email, "password": password},
        follow_redirects=False,
    )
    assert res.status_code == 303


async def test_catalog_shows_five_gyms_and_filters_htmx(client: AsyncClient) -> None:
    """El catálogo muestra las 5 sedes y soporta filtrado parcial HTMX."""
    res = await client.get("/")
    assert res.status_code == 200
    for gym_name in (
        "FitBook Centro",
        "FitBook Norte",
        "FitBook Sur",
        "FitBook Este",
        "FitBook Oeste",
    ):
        assert gym_name in res.text

    htmx_res = await client.get("/?gym_id=1", headers={"HX-Request": "true"})
    assert htmx_res.status_code == 200
    assert "FitBook Centro" in htmx_res.text
    assert "<html" not in htmx_res.text.lower()


async def test_booking_cancellation_and_overbooking_returns_409(
    app_instance,  # type: ignore[no-untyped-def]
    test_db_session_factory: async_sessionmaker[AsyncSession],
) -> None:
    """Valida reserva, prevención de duplicados, HTTP 409 sin plazas y cancelación."""
    # Crear una clase con aforo exacto = 1 para probar el límite
    async with test_db_session_factory() as session:
        gym = await session.scalar(select(Gym).order_by(Gym.id))
        assert gym is not None
        limited_class = FitnessClass(
            gym_id=gym.id,
            title="Clase Única Aforo 1",
            instructor="Coach Test",
            starts_at=datetime.now(UTC) + timedelta(days=2),
            duration_minutes=45,
            max_capacity=1,
        )
        session.add(limited_class)
        await session.commit()
        await session.refresh(limited_class)
        class_id = limited_class.id

    transport = ASGITransport(app=app_instance)
    async with (
        AsyncClient(transport=transport, base_url="http://testserver") as client1,
        AsyncClient(transport=transport, base_url="http://testserver") as client2,
    ):
        client_pw = os.environ["SEED_CLIENT_PASSWORD"]
        await _login(client1, "cliente1@fitbook.local", client_pw)
        await _login(client2, "cliente2@fitbook.local", client_pw)

        # Cliente 1 reserva la última plaza -> 201 Created
        res1 = await client1.post(f"/classes/{class_id}/book")
        assert res1.status_code == 201

        # Cliente 1 intenta reservar de nuevo la misma clase -> 409 Conflict
        dup_res = await client1.post(f"/classes/{class_id}/book")
        assert dup_res.status_code == 409

        # Cliente 2 intenta reservar cuando el aforo ya es 0 -> 409 Conflict (cero overbooking)
        res2 = await client2.post(
            f"/classes/{class_id}/book",
            headers={"HX-Request": "true"},
        )
        assert res2.status_code == 409
        assert "no quedan plazas disponibles" in res2.text.lower()

        # Verificar en BD que solo hay exactamente 1 reserva
        async with test_db_session_factory() as session:
            count = await session.scalar(
                select(func.count(Booking.id)).where(Booking.class_id == class_id)
            )
            assert count == 1

        # Cliente 1 cancela su reserva -> 200 OK y se libera la plaza
        cancel_res = await client1.post(f"/classes/{class_id}/cancel")
        assert cancel_res.status_code == 200

        # Ahora Cliente 2 sí puede reservar la plaza liberada -> 201 Created
        res2_retry = await client2.post(f"/classes/{class_id}/book")
        assert res2_retry.status_code == 201
