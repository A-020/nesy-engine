"""Task 4.3: registration, login, logout and the current user.

    POST /api/auth/register   create an account and sign in       201
    POST /api/auth/login      sign in                              200
    POST /api/auth/logout     sign out (revokes the token, 4.20)   204
    GET  /api/auth/me         the signed-in user                   200 or 401
    PATCH /api/auth/me        change your display name (4.19c)     200, 401 or 422

Anyone can register (decision for this project). The FIRST account created
becomes the admin, so no manual setup is needed for the admin page (4.18).

Error messages are kept general on purpose. Login always says "Invalid email
or password", so an attacker cannot learn which emails have accounts.
"""
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from sqlalchemy import delete, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from api.config import Settings
from api.db import get_db
from api.deps import get_current_user, settings_dep
from api.models import RevokedToken, User, utcnow
from api.schemas import LoginRequest, ProfileUpdate, RegisterRequest, UserOut
from api.security import (COOKIE_NAME, create_token, hash_password, needs_rehash, read_claims,
                          verify_password)

router = APIRouter(prefix="/auth", tags=["auth"])

INVALID_LOGIN = "Invalid email or password"


def _set_session_cookie(response: Response, user: User, s: Settings) -> None:
    token = create_token(user.id, s.jwt_secret.get_secret_value(), s.jwt_expire_minutes)
    response.set_cookie(
        COOKIE_NAME, token,
        max_age=s.jwt_expire_minutes * 60,
        httponly=True,              # page JavaScript cannot read it
        secure=s.cookie_secure,     # HTTPS only when enabled
        samesite="lax",             # not sent on cross-site POSTs (CSRF protection)
        path="/",
    )


def _client_ip(request: Request) -> str:
    return request.client.host if request.client else "unknown"


@router.post("/register", response_model=UserOut, status_code=status.HTTP_201_CREATED)
def register(body: RegisterRequest, response: Response, db: Session = Depends(get_db),
             s: Settings = Depends(settings_dep)) -> User:
    if db.scalar(select(User.id).where(User.email == body.email)):
        raise HTTPException(status.HTTP_409_CONFLICT, "An account with this email already exists")

    is_first = (db.scalar(select(func.count()).select_from(User)) or 0) == 0
    user = User(email=body.email, display_name=body.display_name,
                password_hash=hash_password(body.password),
                role="admin" if is_first else "user", last_login_at=utcnow())
    db.add(user)
    try:
        db.commit()
    except IntegrityError:              # two sign-ups with the same email at the same moment
        db.rollback()
        raise HTTPException(status.HTTP_409_CONFLICT, "An account with this email already exists")

    _set_session_cookie(response, user, s)
    return user


@router.post("/login", response_model=UserOut)
def login(body: LoginRequest, request: Request, response: Response,
          db: Session = Depends(get_db), s: Settings = Depends(settings_dep)) -> User:
    throttle = request.app.state.login_throttle
    ip = _client_ip(request)

    wait = throttle.retry_after(ip, body.email)
    if wait:
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS,
                            f"Too many failed attempts. Try again in {wait // 60 + 1} minutes.",
                            headers={"Retry-After": str(wait)})

    user = db.scalar(select(User).where(User.email == body.email))
    # verify_password runs even when the user does not exist (same timing).
    if not verify_password(body.password, user.password_hash if user else None):
        throttle.record_failure(ip, body.email)
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, INVALID_LOGIN)
    if not user.is_active:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "This account has been disabled")

    throttle.reset(ip, body.email)
    if needs_rehash(user.password_hash):
        user.password_hash = hash_password(body.password)
    user.last_login_at = utcnow()
    db.commit()

    _set_session_cookie(response, user, s)
    return user


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
def logout(request: Request, response: Response, db: Session = Depends(get_db),
           s: Settings = Depends(settings_dep)) -> Response:
    """Task 4.20: the token is revoked (by its jti) until it expires, so a copy of the cookie
    stops working too. Other devices keep their own sessions. Revocations of tokens that have
    expired anyway are removed here, so the table stays small."""
    token = request.cookies.get(COOKIE_NAME)
    claims = read_claims(token, s.jwt_secret.get_secret_value()) if token else None
    now = utcnow()
    db.execute(delete(RevokedToken).where(RevokedToken.expires_at < now))
    if claims and db.get(RevokedToken, claims["jti"]) is None:
        db.add(RevokedToken(jti=claims["jti"],
                            expires_at=datetime.fromtimestamp(claims["exp"], tz=timezone.utc)))
    db.commit()
    response.delete_cookie(COOKIE_NAME, path="/")
    response.status_code = status.HTTP_204_NO_CONTENT
    return response


@router.get("/me", response_model=UserOut)
def me(user: User = Depends(get_current_user)) -> User:
    return user


@router.patch("/me", response_model=UserOut)
def update_me(body: ProfileUpdate, user: User = Depends(get_current_user),
              db: Session = Depends(get_db)) -> User:
    """Task 4.19c: change your own display name. Email, role and password are not changed here."""
    account = db.get(User, user.id)
    account.display_name = body.display_name
    db.commit()
    db.refresh(account)
    return account
