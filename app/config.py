"""Configuración centralizada de FitBook cargada desde variables de entorno."""

import os
import socket
from functools import lru_cache

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


def _default_instance_name() -> str:
    """Resuelve el nombre de instancia desde INSTANCE_NAME, HOSTNAME o el host."""
    return os.getenv("INSTANCE_NAME") or os.getenv("HOSTNAME") or socket.gethostname()


class Settings(BaseSettings):
    """Ajustes de la aplicación leídos exclusivamente desde entorno / .env."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    app_env: str = "production"
    instance_name: str = Field(default_factory=_default_instance_name)

    database_url: str
    redis_url: str

    secret_key: str
    cookie_secure: bool = False
    session_cookie_name: str = "fitbook_session"
    session_ttl_seconds: int = 86400

    db_pool_size: int = 20
    db_max_overflow: int = 30
    redis_max_connections: int = 50

    seed_on_startup: bool = True
    seed_admin_email: str = "admin@fitbook.local"
    seed_admin_password: str | None = None
    seed_client_password: str | None = None


@lru_cache
def get_settings() -> Settings:
    """Devuelve instancia cacheada de Settings."""
    return Settings()
