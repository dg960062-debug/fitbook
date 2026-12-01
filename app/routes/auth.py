"""Rutas de autenticación: registro, login y logout con sesiones en Redis."""

from fastapi import APIRouter, Depends, Form, Request, Response, status
from fastapi.responses import HTMLResponse, RedirectResponse
from pydantic import EmailStr, TypeAdapter, ValidationError
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth import (
    SessionUser,
    clear_session_cookie,
    create_session,
    delete_session,
    get_current_user_optional,
    get_redis,
    hash_password,
    set_session_cookie,
    verify_password,
)
from app.config import Settings, get_settings
from app.database import get_db
from app.models import User
from app.templating import render_template

router = APIRouter(tags=["auth"])
_email_adapter = TypeAdapter(EmailStr)


@router.get("/login", response_class=HTMLResponse)
async def login_page(
    request: Request,
    current_user: SessionUser | None = Depends(get_current_user_optional),
) -> Response:
    """Muestra el formulario de inicio de sesión."""
    if current_user is not None:
        return RedirectResponse(url="/", status_code=status.HTTP_303_SEE_OTHER)
    return render_template(request, "login.html", current_user=None)


@router.post("/login")
async def login_submit(
    request: Request,
    email: str = Form(...),
    password: str = Form(...),
    db: AsyncSession = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> Response:
    """Autentica al usuario y persiste su sesión en Redis."""
    normalized_email = email.strip().lower()
    user = await db.scalar(select(User).where(User.email == normalized_email))

    if user is None or not verify_password(password, user.password_hash):
        return render_template(
            request,
            "login.html",
            context={"error": "Correo o contraseña incorrectos.", "email": normalized_email},
            status_code=status.HTTP_401_UNAUTHORIZED,
        )

    session_user = SessionUser(
        id=user.id,
        email=user.email,
        full_name=user.full_name,
        role=user.role,
    )
    signed_token = await create_session(get_redis(request), session_user, settings)
    response = RedirectResponse(url="/", status_code=status.HTTP_303_SEE_OTHER)
    set_session_cookie(response, signed_token, settings)
    return response


@router.get("/register", response_class=HTMLResponse)
async def register_page(
    request: Request,
    current_user: SessionUser | None = Depends(get_current_user_optional),
) -> Response:
    """Muestra el formulario de registro para nuevos clientes."""
    if current_user is not None:
        return RedirectResponse(url="/", status_code=status.HTTP_303_SEE_OTHER)
    return render_template(request, "register.html", current_user=None)


@router.post("/register")
async def register_submit(
    request: Request,
    email: str = Form(...),
    full_name: str = Form(...),
    password: str = Form(...),
    db: AsyncSession = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> Response:
    """Registra un nuevo cliente (minimización RGPD) e inicia sesión."""
    normalized_email = email.strip().lower()
    clean_name = full_name.strip()

    try:
        _email_adapter.validate_python(normalized_email)
    except ValidationError:
        return render_template(
            request,
            "register.html",
            context={
                "error": "Introduce un correo electrónico válido.",
                "email": normalized_email,
                "full_name": clean_name,
            },
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
        )

    if len(clean_name) < 2 or len(clean_name) > 120:
        return render_template(
            request,
            "register.html",
            context={
                "error": "El nombre completo debe tener entre 2 y 120 caracteres.",
                "email": normalized_email,
                "full_name": clean_name,
            },
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
        )

    if len(password) < 8:
        return render_template(
            request,
            "register.html",
            context={
                "error": "La contraseña debe tener al menos 8 caracteres.",
                "email": normalized_email,
                "full_name": clean_name,
            },
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
        )

    existing = await db.scalar(select(User.id).where(User.email == normalized_email))
    if existing is not None:
        return render_template(
            request,
            "register.html",
            context={
                "error": "Ya existe una cuenta registrada con ese correo.",
                "email": normalized_email,
                "full_name": clean_name,
            },
            status_code=status.HTTP_409_CONFLICT,
        )

    new_user = User(
        email=normalized_email,
        full_name=clean_name,
        password_hash=hash_password(password),
        role="client",
    )
    db.add(new_user)
    try:
        await db.commit()
    except IntegrityError:
        await db.rollback()
        return render_template(
            request,
            "register.html",
            context={
                "error": "Ya existe una cuenta registrada con ese correo.",
                "email": normalized_email,
                "full_name": clean_name,
            },
            status_code=status.HTTP_409_CONFLICT,
        )

    await db.refresh(new_user)
    session_user = SessionUser(
        id=new_user.id,
        email=new_user.email,
        full_name=new_user.full_name,
        role=new_user.role,
    )
    signed_token = await create_session(get_redis(request), session_user, settings)
    response = RedirectResponse(url="/", status_code=status.HTTP_303_SEE_OTHER)
    set_session_cookie(response, signed_token, settings)
    return response


@router.post("/logout")
async def logout(
    request: Request,
    settings: Settings = Depends(get_settings),
) -> Response:
    """Cierra la sesión en Redis y limpia la cookie del navegador."""
    cookie_value = request.cookies.get(settings.session_cookie_name)
    await delete_session(get_redis(request), cookie_value, settings)
    response = RedirectResponse(url="/login", status_code=status.HTTP_303_SEE_OTHER)
    clear_session_cookie(response, settings)
    return response
