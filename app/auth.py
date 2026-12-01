"""Autenticación Argon2 y sesiones centralizadas stateless en Redis."""

import hashlib
import hmac
import json
import secrets
from typing import Any

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerifyMismatchError
from fastapi import Depends, HTTPException, Request, Response, status
from pydantic import BaseModel
from redis.asyncio import Redis

from app.config import Settings, get_settings

_password_hasher = PasswordHasher()
SESSION_KEY_PREFIX = "fitbook:session:"


class SessionUser(BaseModel):
    """Datos mínimos del usuario almacenados en la sesión de Redis."""

    id: int
    email: str
    full_name: str
    role: str


def hash_password(plain_password: str) -> str:
    """Genera un hash Argon2id seguro."""
    return _password_hasher.hash(plain_password)


def verify_password(plain_password: str, password_hash: str) -> bool:
    """Verifica una contraseña contra su hash Argon2id."""
    try:
        return _password_hasher.verify(password_hash, plain_password)
    except (VerifyMismatchError, InvalidHashError):
        return False


def _sign_session_id(session_id: str, secret_key: str) -> str:
    sig = hmac.new(
        secret_key.encode("utf-8"),
        session_id.encode("utf-8"),
        hashlib.sha256,
    ).hexdigest()
    return f"{session_id}.{sig}"


def _unsign_session_id(cookie_value: str, secret_key: str) -> str | None:
    if "." not in cookie_value:
        return None
    session_id, provided_sig = cookie_value.rsplit(".", 1)
    if not session_id or not provided_sig:
        return None
    expected_sig = hmac.new(
        secret_key.encode("utf-8"),
        session_id.encode("utf-8"),
        hashlib.sha256,
    ).hexdigest()
    if hmac.compare_digest(provided_sig, expected_sig):
        return session_id
    return None


def get_redis(request: Request) -> Redis:
    """Obtiene el cliente Redis compartido desde el estado de la aplicación."""
    redis_client: Any = request.app.state.redis
    return redis_client


async def create_session(
    redis_client: Redis,
    user: SessionUser,
    settings: Settings,
) -> str:
    """Crea una sesión en Redis y devuelve el valor firmado de cookie."""
    session_id = secrets.token_urlsafe(32)
    key = f"{SESSION_KEY_PREFIX}{session_id}"
    await redis_client.set(
        key,
        user.model_dump_json(),
        ex=settings.session_ttl_seconds,
    )
    return _sign_session_id(session_id, settings.secret_key)


async def delete_session(
    redis_client: Redis,
    cookie_value: str | None,
    settings: Settings,
) -> None:
    """Elimina la sesión en Redis si la cookie es válida."""
    if not cookie_value:
        return
    session_id = _unsign_session_id(cookie_value, settings.secret_key)
    if session_id:
        await redis_client.delete(f"{SESSION_KEY_PREFIX}{session_id}")


def set_session_cookie(response: Response, signed_token: str, settings: Settings) -> None:
    """Configura la cookie de sesión con atributos de seguridad."""
    response.set_cookie(
        key=settings.session_cookie_name,
        value=signed_token,
        httponly=True,
        samesite="lax",
        secure=settings.cookie_secure,
        max_age=settings.session_ttl_seconds,
        path="/",
    )


def clear_session_cookie(response: Response, settings: Settings) -> None:
    """Invalida la cookie de sesión en el cliente."""
    response.delete_cookie(
        key=settings.session_cookie_name,
        httponly=True,
        samesite="lax",
        secure=settings.cookie_secure,
        path="/",
    )


async def get_current_user_optional(
    request: Request,
    settings: Settings = Depends(get_settings),
) -> SessionUser | None:
    """Recupera el usuario autenticado desde la cookie + Redis, o None si no hay sesión."""
    cookie_value = request.cookies.get(settings.session_cookie_name)
    if not cookie_value:
        return None
    session_id = _unsign_session_id(cookie_value, settings.secret_key)
    if not session_id:
        return None

    redis_client = get_redis(request)
    raw_data = await redis_client.get(f"{SESSION_KEY_PREFIX}{session_id}")
    if not raw_data:
        return None

    if isinstance(raw_data, bytes):
        raw_data = raw_data.decode("utf-8")
    try:
        payload = json.loads(raw_data)
        return SessionUser.model_validate(payload)
    except (json.JSONDecodeError, ValueError):
        return None


async def require_user(
    user: SessionUser | None = Depends(get_current_user_optional),
) -> SessionUser:
    """Exige un usuario autenticado; de lo contrario devuelve HTTP 401."""
    if user is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Debes iniciar sesión para realizar esta acción.",
        )
    return user


async def require_admin(
    user: SessionUser = Depends(require_user),
) -> SessionUser:
    """Exige rol admin; devuelve HTTP 403 para clientes sin privilegios."""
    if user.role != "admin":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Acceso denegado: se requieren permisos de administrador.",
        )
    return user
