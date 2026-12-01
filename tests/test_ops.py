"""Tests de observabilidad (/health, /metrics), indicador de instancia y seed idempotente."""

import os

from httpx import AsyncClient
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.config import get_settings
from app.models import FitnessClass, Gym, User
from app.seed import seed_database


async def test_health_ok_and_instance_footer(client: AsyncClient) -> None:
    """Verifica /health 200 y el indicador discreto de instancia en el footer HTML."""
    res = await client.get("/health")
    assert res.status_code == 200
    payload = res.json()
    assert payload == {
        "status": "ok",
        "instance": "fitbook-test-node",
        "db": "up",
        "redis": "up",
    }

    home_res = await client.get("/")
    assert home_res.status_code == 200
    assert "Instancia: fitbook-test-node" in home_res.text


async def test_health_returns_503_when_redis_down(
    client: AsyncClient,
    redis_client: object,
) -> None:
    """Si Redis falla, /health debe responder HTTP 503."""
    if hasattr(redis_client, "should_fail_ping"):
        redis_client.should_fail_ping = True
        res = await client.get("/health")
        assert res.status_code == 503
        payload = res.json()
        assert payload["status"] == "degraded"
        assert payload["redis"] == "down"
        redis_client.should_fail_ping = False
    else:
        # En CI con Redis real, simulamos fallo temporal en app.state.redis
        original = client._transport.app.state.redis  # type: ignore[attr-defined]

        class _BrokenRedis:
            async def ping(self) -> bool:
                raise ConnectionError("down")

        client._transport.app.state.redis = _BrokenRedis()  # type: ignore[attr-defined]
        try:
            res = await client.get("/health")
            assert res.status_code == 503
            assert res.json()["redis"] == "down"
        finally:
            client._transport.app.state.redis = original  # type: ignore[attr-defined]


async def test_metrics_exposes_prometheus_and_custom_booking_counter(
    client: AsyncClient,
    test_db_session_factory: async_sessionmaker[AsyncSession],
) -> None:
    """Verifica /metrics con histogramas HTTP y fitbook_bookings_total."""
    # Realizar una reserva para incrementar métricas
    await client.post(
        "/login",
        data={
            "email": "cliente1@fitbook.local",
            "password": os.environ["SEED_CLIENT_PASSWORD"],
        },
    )
    async with test_db_session_factory() as session:
        first_class = await session.scalar(select(FitnessClass).order_by(FitnessClass.id))
        assert first_class is not None
        class_id = first_class.id

    book_res = await client.post(f"/classes/{class_id}/book")
    assert book_res.status_code == 201

    metrics_res = await client.get("/metrics")
    assert metrics_res.status_code == 200
    body = metrics_res.text
    assert "http_request_duration_seconds_bucket" in body
    assert "fitbook_bookings_total" in body
    assert 'action="created"' in body
    assert 'action="cancelled"' in body
    assert 'action="rejected_full"' in body


async def test_seed_is_idempotent(
    test_db_session_factory: async_sessionmaker[AsyncSession],
) -> None:
    """Ejecutar seed_database varias veces no duplica sedes, usuarios ni clases."""
    settings = get_settings()
    async with test_db_session_factory() as session:
        await seed_database(session, settings)
        gyms_count = await session.scalar(select(func.count(Gym.id)))
        users_count = await session.scalar(select(func.count(User.id)))
        classes_count = await session.scalar(select(func.count(FitnessClass.id)))

    assert gyms_count == 5
    assert users_count == 3
    assert classes_count is not None and classes_count >= 20
