import asyncio
from fastapi import APIRouter, Request, Response, Depends, HTTPException
from sqlalchemy import select, update
from app.core.security import passwords, DUMMY_HASH, issue_tokens, decode_token, digest, current_user, audit
from app.database.models import User, RefreshToken, now
from app.schemas.requests import Credentials, SettingsPatch

router = APIRouter(prefix="/api/auth", tags=["authentication"])


def token_response(response, session, user, settings):
    access, refresh = issue_tokens(session, user, settings)
    response.set_cookie(
        "pais_refresh",
        refresh,
        httponly=True,
        secure=settings.env == "production",
        samesite="strict",
        path="/api/auth",
        max_age=settings.refresh_days * 86400,
    )
    return {
        "access_token": access,
        "token_type": "bearer",
        "user": {
            "id": user.id,
            "email": user.email,
            "role": user.role,
            "memory_enabled": user.memory_enabled,
        },
    }


@router.post("/register", status_code=201)
async def register(body: Credentials, request: Request, response: Response):
    password_hash = await asyncio.to_thread(passwords.hash, body.password)
    with request.app.state.db.session() as session:
        if session.scalar(select(User).where(User.email == body.email)):
            raise HTTPException(409, "Registration unavailable for this email")
        user = User(email=body.email, password_hash=password_hash)
        session.add(user)
        session.flush()
        audit(session, user.id, "registered")
        return token_response(response, session, user, request.app.state.settings)


@router.post("/login")
async def login(body: Credentials, request: Request, response: Response):
    with request.app.state.db.session() as session:
        user = session.scalar(select(User).where(User.email == body.email))
        valid = await asyncio.to_thread(
            passwords.verify, body.password, user.password_hash if user else DUMMY_HASH
        )
        if not user or not valid:
            raise HTTPException(401, "Invalid email or password")
        audit(session, user.id, "login")
        return token_response(response, session, user, request.app.state.settings)


def refresh_origin(request):
    origin = request.headers.get("origin")
    if origin and origin not in request.app.state.settings.cors_origins:
        raise HTTPException(403, "Origin is not allowed")
    if request.headers.get("x-pais-csrf") != "1":
        raise HTTPException(403, "Refresh requests require X-PAIS-CSRF: 1")


@router.post("/refresh")
def refresh(request: Request, response: Response):
    refresh_origin(request)
    token = request.cookies.get("pais_refresh", "")
    payload = decode_token(token, request.app.state.settings, "refresh")
    with request.app.state.db.session() as session:
        result = session.execute(
            update(RefreshToken)
            .where(
                RefreshToken.token_hash == digest(token),
                RefreshToken.revoked.is_(False),
                RefreshToken.expires_at > now(),
            )
            .values(revoked=True)
        )
        if result.rowcount != 1:
            raise HTTPException(401, "Refresh token is no longer valid")
        user = session.get(User, payload["sub"])
        if not user:
            raise HTTPException(401, "Account unavailable")
        return token_response(response, session, user, request.app.state.settings)


@router.post("/logout")
def logout(request: Request, response: Response):
    refresh_origin(request)
    with request.app.state.db.session() as session:
        session.execute(
            update(RefreshToken)
            .where(RefreshToken.token_hash == digest(request.cookies.get("pais_refresh", "")))
            .values(revoked=True)
        )
    response.delete_cookie("pais_refresh", path="/api/auth")
    return {"status": "logged_out"}


@router.get("/me")
def me(user=Depends(current_user)):
    return {"id": user.id, "email": user.email, "role": user.role, "memory_enabled": user.memory_enabled}


@router.patch("/me")
def update_me(body: SettingsPatch, request: Request, user=Depends(current_user)):
    with request.app.state.db.session() as session:
        record = session.get(User, user.id)
        record.memory_enabled = body.memory_enabled
        audit(session, user.id, "memory_settings_changed", enabled=body.memory_enabled)
    return {"memory_enabled": body.memory_enabled}
