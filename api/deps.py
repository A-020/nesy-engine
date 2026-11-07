"""Shared FastAPI dependencies.

Route functions ask for what they need, for example:

    @router.get("/conversations")
    def list_chats(user: User = Depends(get_current_user),
                   db: Session = Depends(get_db)): ...

`get_db` (Task 4.2) lives in api/db.py.
"""
from fastapi import Depends, HTTPException, Request, status
from sqlalchemy.orm import Session

from api.config import Settings, get_settings
from api.db import get_db
from api.models import RevokedToken, User
from api.security import COOKIE_NAME, read_claims


def settings_dep(request: Request) -> Settings:
    """The settings this app was created with (tests pass their own)."""
    return getattr(request.app.state, "settings", None) or get_settings()


def get_service(request: Request):
    """The shared NeSyService, or 503 if it failed to start."""
    service = getattr(request.app.state, "service", None)
    if service is None:
        error = getattr(request.app.state, "service_error", None) or "Service not started"
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                            detail=f"The reasoning service is not available. {error}")
    return service


def get_pool(request: Request, service=Depends(get_service)):
    """Task 4.16: services by local model. 503 (from get_service) if nothing started."""
    pool = getattr(request.app.state, "service_pool", None)
    if pool is None or pool.base is not service:
        from api.model_pool import ServicePool
        pool = request.app.state.service_pool = ServicePool(service)
    return pool


# ---------------------------------------------------------------- Task 4.3

_NOT_SIGNED_IN = HTTPException(status.HTTP_401_UNAUTHORIZED, "Please sign in",
                               headers={"WWW-Authenticate": "Cookie"})


def get_current_user(request: Request, db: Session = Depends(get_db),
                     s: Settings = Depends(settings_dep)) -> User:
    """The signed-in user from the session cookie, or 401.

    The user is reloaded from the database on every request, so a disabled
    account is locked out at once, even with a token that has not expired.
    A token ended by logout (revoked_tokens, Task 4.20) is refused too.
    """
    token = request.cookies.get(COOKIE_NAME)
    claims = read_claims(token, s.jwt_secret.get_secret_value()) if token else None
    # Task 4.20: a token ended by logout is refused, even before it expires.
    if claims and db.get(RevokedToken, claims["jti"]) is not None:
        claims = None
    user = db.get(User, claims["sub"]) if claims else None
    if user is None or not user.is_active:
        raise _NOT_SIGNED_IN
    return user


def require_admin(user: User = Depends(get_current_user)) -> User:
    if user.role != "admin":
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Admin access only")
    return user
