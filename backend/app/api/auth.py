from fastapi import APIRouter, Request, Response
from pydantic import BaseModel, ConfigDict, EmailStr, Field
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from app.config import settings
from app.core.cache import rate_limit
from app.core.errors import Conflict, Unauthorized
from app.core.security import (
    COOKIE,
    DB,
    CurrentUser,
    create_session_token,
    hash_password,
    set_session_cookie,
    verify_password,
)
from app.models import User

router = APIRouter(prefix="/auth", tags=["auth"])


class RegisterIn(BaseModel):
    email: EmailStr
    name: str = Field(min_length=1, max_length=120)
    password: str = Field(min_length=10, max_length=128)


class LoginIn(BaseModel):
    email: EmailStr
    password: str = Field(max_length=128)


class UserOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    email: str
    name: str
    role: str


class SessionOut(BaseModel):
    access_token: str
    token_type: str = "bearer"
    user: UserOut


def _start_session(response: Response, user: User) -> SessionOut:
    token = create_session_token(user)
    set_session_cookie(response, token)
    return SessionOut(access_token=token, user=UserOut.model_validate(user))


@router.post("/register", status_code=201)
def register(body: RegisterIn, request: Request, response: Response, db: DB) -> SessionOut:
    """New accounts always get the default role; only an admin can raise it."""
    rate_limit(f"register:{request.client.host}", settings.login_attempts_per_minute)
    user = User(email=body.email.lower(), name=body.name, password_hash=hash_password(body.password))
    db.add(user)
    try:
        db.commit()
    except IntegrityError as exc:
        raise Conflict("An account with this email already exists.") from exc
    return _start_session(response, user)


@router.post("/login")
def login(body: LoginIn, request: Request, response: Response, db: DB) -> SessionOut:
    email = body.email.lower()
    rate_limit(f"login:{request.client.host}:{email}", settings.login_attempts_per_minute)
    user = db.scalar(select(User).where(User.email == email))
    if not verify_password(body.password, user.password_hash if user else None):
        raise Unauthorized("Email or password is incorrect.")
    if not user.is_active:
        raise Unauthorized("This account is not active.")
    return _start_session(response, user)


@router.post("/logout", status_code=204)
def logout(response: Response) -> None:
    response.delete_cookie(COOKIE, path="/")


@router.get("/me")
def me(user: CurrentUser) -> UserOut:
    return UserOut.model_validate(user)
