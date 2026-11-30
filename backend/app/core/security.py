import hashlib
import json
import re
from pathlib import Path
from datetime import datetime, timedelta, timezone

import jwt
from fastapi import HTTPException, Request
from pwdlib import PasswordHash
from sqlalchemy import select

from app.database.models import User, RefreshToken, AuditLog, uid

passwords = PasswordHash.recommended()
DUMMY_HASH = passwords.hash("constant-time-missing-account")
SECRET_PATTERN = re.compile(
    r"(?i)(?:password|passwd|api[_ -]?key|secret|access[_ -]?token|private[_ -]?key)\s*[:=]\s*\S+"
    r"|\bsk-[A-Za-z0-9_-]{12,}|-----BEGIN .*PRIVATE KEY-----|\b(?:\d[ -]*?){13,19}\b"
)


def contains_secret(text: str) -> bool:
    return bool(SECRET_PATTERN.search(text))


def redact(text: str) -> str:
    return SECRET_PATTERN.sub("[REDACTED]", text)


def digest(value) -> str:
    if not isinstance(value, str):
        value = json.dumps(value, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(value.encode()).hexdigest()


def owned(session, model, identifier: str, user_id: str):
    record = session.scalar(select(model).where(model.id == identifier, model.user_id == user_id))
    if record is None:
        raise HTTPException(404, "Resource not found")
    return record


def audit(session, user_id, action, resource_id="", **details):
    session.add(AuditLog(user_id=user_id, action=action, resource_id=resource_id, details=details))


def confined(root: Path, relative: str) -> Path:
    if not relative or "\\" in relative or ":" in relative or relative.startswith("/"):
        raise ValueError("Use a relative workspace path with forward slashes")
    parts = Path(relative).parts
    if any(p in ("..", ".git", ".env", ".ssh", ".aws", ".codex", ".agents") for p in parts):
        raise ValueError("Protected or traversing path")
    root = root.resolve()
    target = root.joinpath(relative).resolve()
    if not target.is_relative_to(root) or target == root:
        raise ValueError("Path escapes workspace")
    current = root
    for part in parts:
        current = current / part
        if current.is_symlink() or (hasattr(current, "is_junction") and current.is_junction()):
            raise ValueError("Symlinks and junctions are not allowed")
    return target


def issue_tokens(session, user, settings):
    timestamp = datetime.now(timezone.utc)
    base = {"sub": user.id, "iat": timestamp, "iss": "pais", "aud": "pais"}
    access = jwt.encode(
        {
            **base,
            "type": "access",
            "jti": uid(),
            "exp": timestamp + timedelta(minutes=settings.access_minutes),
        },
        settings.jwt_secret.get_secret_value(),
        algorithm="HS256",
    )
    expiry = timestamp + timedelta(days=settings.refresh_days)
    refresh = jwt.encode(
        {**base, "type": "refresh", "jti": uid(), "exp": expiry},
        settings.jwt_secret.get_secret_value(),
        algorithm="HS256",
    )
    session.add(RefreshToken(user_id=user.id, token_hash=digest(refresh), expires_at=expiry.isoformat()))
    return access, refresh


def decode_token(token, settings, kind="access"):
    try:
        payload = jwt.decode(
            token,
            settings.jwt_secret.get_secret_value(),
            algorithms=["HS256"],
            audience="pais",
            issuer="pais",
            options={"require": ["exp", "sub", "iat", "jti"]},
        )
        if payload.get("type") != kind:
            raise jwt.InvalidTokenError()
        return payload
    except jwt.InvalidTokenError:
        raise HTTPException(401, "Invalid or expired token") from None


def current_user(request: Request):
    header = request.headers.get("authorization", "")
    if not header.startswith("Bearer "):
        raise HTTPException(401, "Authentication required")
    payload = decode_token(header[7:], request.app.state.settings)
    with request.app.state.db.session() as session:
        user = session.get(User, payload["sub"])
        if not user or user.role not in {"user", "admin"}:
            raise HTTPException(401, "Account unavailable")
        return user
