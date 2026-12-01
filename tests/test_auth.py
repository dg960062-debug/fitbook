"""Tests de autenticación, Argon2, sesiones en Redis y minimización RGPD."""

from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.models import User


async def test_user_model_gdpr_minimization() -> None:
    """Verifica que el modelo User solo almacena los campos mínimos RGPD."""
    column_names = {col.name for col in User.__table__.columns}
    assert column_names == {"id", "email", "full_name", "password_hash", "role", "created_at"}


async def test_register_login_logout_flow(
    client: AsyncClient,
    test_db_session_factory: async_sessionmaker[AsyncSession],
) -> None:
    """Valida registro con Argon2, cookie HttpOnly/SameSite, login y logout."""
    reg_res = await client.post(
        "/register",
        data={
            "email": "Nuevo@FitBook.es",
            "full_name": "Ana Prueba",
            "password": "SuperPassword123",
        },
        follow_redirects=False,
    )
    assert reg_res.status_code == 303
    assert reg_res.headers["location"] == "/"

    set_cookie_header = reg_res.headers.get("set-cookie", "").lower()
    assert "fitbook_session=" in set_cookie_header
    assert "httponly" in set_cookie_header
    assert "samesite=lax" in set_cookie_header

    # Verificar almacenamiento seguro en BD (email normalizado, rol client, hash Argon2)
    async with test_db_session_factory() as session:
        user = await session.scalar(select(User).where(User.email == "nuevo@fitbook.es"))
        assert user is not None
        assert user.role == "client"
        assert user.password_hash.startswith("$argon2")

    # Registro duplicado -> 409 Conflict
    dup_res = await client.post(
        "/register",
        data={
            "email": "nuevo@fitbook.es",
            "full_name": "Ana Duplicada",
            "password": "SuperPassword123",
        },
    )
    assert dup_res.status_code == 409

    # Acceso autenticado a Mis Reservas
    bookings_res = await client.get("/my-bookings", follow_redirects=False)
    assert bookings_res.status_code == 200

    # Logout destruye la sesión en Redis y redirige a /login
    logout_res = await client.post("/logout", follow_redirects=False)
    assert logout_res.status_code == 303
    assert logout_res.headers["location"] == "/login"

    # Tras logout ya no puede acceder a /my-bookings
    after_logout = await client.get("/my-bookings", follow_redirects=False)
    assert after_logout.status_code == 303
    assert after_logout.headers["location"] == "/login"


async def test_login_invalid_credentials_returns_401(client: AsyncClient) -> None:
    """Un login con contraseña errónea debe devolver HTTP 401."""
    res = await client.post(
        "/login",
        data={"email": "cliente1@fitbook.local", "password": "wrong-password"},
        follow_redirects=False,
    )
    assert res.status_code == 401
