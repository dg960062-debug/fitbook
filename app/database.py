"""Gestión del motor y sesiones asíncronas de SQLAlchemy 2.0."""

from collections.abc import AsyncGenerator

from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

from app.config import Settings, get_settings


def create_engine_from_settings(settings: Settings) -> AsyncEngine:
    """Crea el motor asíncrono adaptado al dialecto configurado."""
    kwargs: dict[str, object] = {
        "echo": False,
        "pool_pre_ping": True,
    }
    if settings.database_url.startswith("postgresql"):
        kwargs["pool_size"] = settings.db_pool_size
        kwargs["max_overflow"] = settings.db_max_overflow
    return create_async_engine(settings.database_url, **kwargs)


_settings = get_settings()
engine: AsyncEngine = create_engine_from_settings(_settings)
async_session_factory: async_sessionmaker[AsyncSession] = async_sessionmaker(
    bind=engine,
    class_=AsyncSession,
    expire_on_commit=False,
    autoflush=False,
)


async def get_db() -> AsyncGenerator[AsyncSession, None]:
    """Dependencia FastAPI que provee una sesión de base de datos."""
    async with async_session_factory() as session:
        yield session
