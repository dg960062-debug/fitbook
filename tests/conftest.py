"""Fixtures compartidas para tests unitarios y de integración de FitBook."""

import os
from collections.abc import AsyncGenerator
from pathlib import Path

# Configurar variables de entorno requeridas antes de importar la aplicación
os.environ.setdefault("APP_ENV", "test")
os.environ.setdefault("INSTANCE_NAME", "fitbook-test-node")
os.environ.setdefault("DATABASE_URL", "sqlite+aiosqlite:///./test_bootstrap.db")
os.environ.setdefault("REDIS_URL", "redis://localhost:6379/15")
os.environ.setdefault("SECRET_KEY", "test-secret-key-for-pytest-only-32chars")
os.environ.setdefault("COOKIE_SECURE", "false")
os.environ.setdefault("SEED_ON_STARTUP", "false")
os.environ.setdefault("SEED_ADMIN_PASSWORD", "AdminTest123!")
os.environ.setdefault("SEED_CLIENT_PASSWORD", "ClientTest123!")

import pytest_asyncio  # noqa: E402
from httpx import ASGITransport, AsyncClient  # noqa: E402
from sqlalchemy import event  # noqa: E402
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine  # noqa: E402

from app.config import get_settings  # noqa: E402
from app.database import get_db  # noqa: E402
from app.main import create_app  # noqa: E402
from app.models import Base  # noqa: E402
from app.seed import seed_database  # noqa: E402


class InMemoryRedis:
    """Implementación mínima en memoria compatible con redis.asyncio para tests locales."""

    def __init__(self) -> None:
        self._store: dict[str, str] = {}
        self.should_fail_ping: bool = False

    async def get(self, key: str) -> str | None:
        return self._store.get(key)

    async def set(self, key: str, value: str, ex: int | None = None) -> bool:  # noqa: ARG002
        self._store[key] = value
        return True

    async def delete(self, *keys: str) -> int:
        deleted = 0
        for key in keys:
            if key in self._store:
                del self._store[key]
                deleted += 1
        return deleted

    async def ping(self) -> bool:
        if self.should_fail_ping:
            raise ConnectionError("Redis simulado caído")
        return True

    async def flushdb(self) -> None:
        self._store.clear()

    async def aclose(self) -> None:
        return None


@pytest_asyncio.fixture
async def test_db_session_factory(
    tmp_path: Path,
) -> AsyncGenerator[async_sessionmaker[AsyncSession], None]:
    """Crea un motor limpio por test (PostgreSQL si TEST_DATABASE_URL existe, o SQLite)."""
    test_db_url = os.getenv("TEST_DATABASE_URL")
    if test_db_url:
        engine = create_async_engine(test_db_url, pool_pre_ping=True)
    else:
        db_file = tmp_path / "fitbook_test.db"
        engine = create_async_engine(
            f"sqlite+aiosqlite:///{db_file}",
            connect_args={"timeout": 30},
        )

        @event.listens_for(engine.sync_engine, "connect")
        def _enable_sqlite_fk(dbapi_conn, _conn_record) -> None:  # type: ignore[no-untyped-def]
            cursor = dbapi_conn.cursor()
            cursor.execute("PRAGMA foreign_keys=ON")
            cursor.close()

    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)
        await conn.run_sync(Base.metadata.create_all)

    session_factory = async_sessionmaker(
        bind=engine,
        class_=AsyncSession,
        expire_on_commit=False,
        autoflush=False,
    )

    settings = get_settings()
    async with session_factory() as seed_session:
        await seed_database(seed_session, settings)

    try:
        yield session_factory
    finally:
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.drop_all)
        await engine.dispose()


@pytest_asyncio.fixture
async def redis_client() -> AsyncGenerator[object, None]:
    """Provee Redis real si TEST_REDIS_URL está definida, o InMemoryRedis en local."""
    test_redis_url = os.getenv("TEST_REDIS_URL")
    if test_redis_url:
        from redis.asyncio import Redis

        client = Redis.from_url(test_redis_url, decode_responses=True)
        await client.flushdb()
        try:
            yield client
        finally:
            await client.flushdb()
            await client.aclose()
    else:
        client = InMemoryRedis()
        yield client


@pytest_asyncio.fixture
async def app_instance(
    test_db_session_factory: async_sessionmaker[AsyncSession],
    redis_client: object,
):
    """Instancia FastAPI aislada con DB y Redis de pruebas."""
    app = create_app()
    app.state.redis = redis_client

    async def _override_get_db() -> AsyncGenerator[AsyncSession, None]:
        async with test_db_session_factory() as session:
            yield session

    app.dependency_overrides[get_db] = _override_get_db
    return app


@pytest_asyncio.fixture
async def client(app_instance) -> AsyncGenerator[AsyncClient, None]:  # type: ignore[no-untyped-def]
    """Cliente HTTP asíncrono conectado a la app ASGI."""
    transport = ASGITransport(app=app_instance)
    async with AsyncClient(transport=transport, base_url="http://testserver") as ac:
        yield ac
