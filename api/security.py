"""Task 4.3: passwords, session tokens and login throttling.

Passwords
    Hashed with Argon2id (argon2-cffi), the current OWASP recommendation.
    The plain password is never stored or logged.

Session tokens
    A signed JWT (HS256) holding the user ID and an expiry time. It is sent to
    the browser in an httpOnly cookie, so page JavaScript cannot read it.
    The role is NOT trusted from the token: every request reloads the user
    from the database, so a disabled account or a role change takes effect
    at once.

    Task 4.20: every token has a unique ID (jti). Logout records it in the
    revoked_tokens table, so a copied cookie stops working when its owner signs
    out (before 4.20 it kept working until it expired, up to 7 days). A token
    without a jti (issued before 4.20) is no longer accepted.

Login throttling
    After MAX_FAILURES wrong passwords for one email from one IP address
    within WINDOW_S seconds, further attempts are refused until the window
    passes. This slows down password guessing. It is kept in memory, which
    is enough for one server process.
"""
import threading
import time
import uuid
from collections import defaultdict, deque
from datetime import datetime, timedelta, timezone
from typing import Any, Deque, Dict, Optional, Tuple

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError, VerifyMismatchError

COOKIE_NAME = "nesy_session"
JWT_ALGORITHM = "HS256"

_hasher = PasswordHasher()
# Checked when the email does not exist, so a missing account takes as long
# as a wrong password. Otherwise response time would reveal which emails exist.
_DUMMY_HASH = _hasher.hash("not-a-real-password")


# ---------------------------------------------------------------- passwords

def hash_password(password: str) -> str:
    return _hasher.hash(password)


def verify_password(password: str, password_hash: Optional[str]) -> bool:
    try:
        return _hasher.verify(password_hash or _DUMMY_HASH, password) and password_hash is not None
    except (VerifyMismatchError, VerificationError, InvalidHashError):
        return False


def needs_rehash(password_hash: str) -> bool:
    """True when the hashing settings have become stronger since this hash was made."""
    return _hasher.check_needs_rehash(password_hash)


# ---------------------------------------------------------------- tokens

def create_token(user_id: str, secret: str, expire_minutes: int) -> str:
    now = datetime.now(timezone.utc)
    claims = {"sub": user_id, "jti": uuid.uuid4().hex, "iat": now,
              "exp": now + timedelta(minutes=expire_minutes)}
    return jwt.encode(claims, secret, algorithm=JWT_ALGORITHM)


def read_claims(token: str, secret: str) -> Optional[Dict[str, Any]]:
    """The token's claims (sub, jti, exp), or None if it is invalid, altered, expired or has no
    jti (Task 4.20)."""
    try:
        return jwt.decode(token, secret, algorithms=[JWT_ALGORITHM],
                          options={"require": ["sub", "exp", "jti"]})
    except jwt.PyJWTError:
        return None


def read_token(token: str, secret: str) -> Optional[str]:
    """Returns the user ID, or None if the token is invalid, altered or expired."""
    claims = read_claims(token, secret)
    return claims["sub"] if claims else None


# ---------------------------------------------------------------- throttling

class LoginThrottle:
    MAX_FAILURES = 5
    WINDOW_S = 15 * 60

    def __init__(self, max_failures: int = MAX_FAILURES, window_s: float = WINDOW_S,
                 clock=time.monotonic):
        self.max_failures = max_failures
        self.window_s = window_s
        self.clock = clock
        self._failures: Dict[Tuple[str, str], Deque[float]] = defaultdict(deque)
        self._lock = threading.Lock()

    def _trim(self, key) -> Deque[float]:
        q = self._failures[key]
        cutoff = self.clock() - self.window_s
        while q and q[0] < cutoff:
            q.popleft()
        return q

    def retry_after(self, ip: str, email: str) -> int:
        """Seconds until the next attempt is allowed. 0 means allowed now."""
        with self._lock:
            q = self._trim((ip, email))
            if len(q) < self.max_failures:
                return 0
            return max(1, int(q[0] + self.window_s - self.clock()))

    def record_failure(self, ip: str, email: str) -> None:
        with self._lock:
            self._trim((ip, email)).append(self.clock())

    def reset(self, ip: str, email: str) -> None:
        with self._lock:
            self._failures.pop((ip, email), None)
