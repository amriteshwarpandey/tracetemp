"""Password hashing, session tokens and the FastAPI dependencies that enforce them."""

import hashlib
import secrets
from datetime import timedelta
from typing import Annotated

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError
from fastapi import Depends, Request, Response, WebSocket
from sqlalchemy.orm import Session

from app.config import settings
from app.core.db import SessionLocal, get_db, utcnow
from app.core.errors import Forbidden, Unauthorized
from app.models import User

COOKIE = "session"
AUDIENCE = "session"
_hasher = PasswordHasher()
# Verified when the email is unknown, so both paths cost the same time.
_DUMMY_HASH = _hasher.hash(secrets.token_urlsafe(16))


def hash_password(password: str) -> str:
    return _hasher.hash(password)


def verify_password(password: str, password_hash: str | None) -> bool:
    try:
        return _hasher.verify(password_hash or _DUMMY_HASH, password) and password_hash is not None
    except (VerificationError, InvalidHashError):
        return False


def new_secret(prefix: str) -> tuple[str, str]:
    """Return (secret shown once, hash to store). The secret has 256 random bits, so a fast
    hash is enough; slow hashing only matters for guessable passwords."""
    secret = f"{prefix}_{secrets.token_urlsafe(32)}"
    return secret, hash_secret(secret)


def hash_secret(secret: str) -> str:
    return hashlib.sha256(secret.encode()).hexdigest()


def create_session_token(user: User) -> str:
    now = utcnow()
    claims = {
        "sub": user.id,
        "aud": AUDIENCE,
        "iat": now,
        "exp": now + timedelta(minutes=settings.access_token_minutes),
    }
    return jwt.encode(claims, settings.secret_key, algorithm="HS256")


def set_session_cookie(response: Response, token: str) -> None:
    # HttpOnly keeps the token away from scripts; SameSite=Lax stops cross-site POSTs carrying it.
    response.set_cookie(
        COOKIE,
        token,
        max_age=settings.access_token_minutes * 60,
        httponly=True,
        secure=settings.is_production,
        samesite="lax",
        path="/",
    )


def user_from_token(db: Session, token: str | None) -> User:
    if not token:
        raise Unauthorized("Sign in to continue.")
    try:
        claims = jwt.decode(
            token,
            settings.secret_key,
            algorithms=["HS256"],
            audience=AUDIENCE,
            options={"require": ["exp", "sub"]},
        )
    except jwt.PyJWTError as exc:
        raise Unauthorized("Your session has expired. Sign in again.") from exc
    user = db.get(User, claims["sub"])
    if user is None or not user.is_active:
        raise Unauthorized("This account is not active.")
    return user


def bearer_token(request: Request) -> str | None:
    scheme, _, value = request.headers.get("authorization", "").partition(" ")
    return value.strip() if scheme.lower() == "bearer" else None


def current_user(request: Request, db: Annotated[Session, Depends(get_db)]) -> User:
    return user_from_token(db, bearer_token(request) or request.cookies.get(COOKIE))


DB = Annotated[Session, Depends(get_db)]
CurrentUser = Annotated[User, Depends(current_user)]


def require_role(*roles: str):
    def check(user: CurrentUser) -> User:
        if user.role not in roles:
            raise Forbidden("Your role does not allow this.")
        return user

    return check


def websocket_user(ws: WebSocket) -> User | None:
    """Cookies are sent on cross-origin WebSocket handshakes, so the origin is checked too."""
    origin = ws.headers.get("origin")
    if origin and origin not in settings.allowed_origins:
        return None
    with SessionLocal() as db:
        try:
            return user_from_token(db, ws.cookies.get(COOKIE))
        except Unauthorized:
            return None
