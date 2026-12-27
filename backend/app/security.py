"""Password hashing, access tokens and opaque token handling."""

import hashlib
import hmac
import secrets
from datetime import UTC, datetime, timedelta

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import Argon2Error, InvalidHashError

from app.config import Settings

ALGORITHM = "HS256"
ISSUER = "novatech-operations-api"
AUDIENCE = "novatech-web"
PASSWORD_MIN, PASSWORD_MAX = 12, 128

_hasher = PasswordHasher()  # Argon2id with the library's recommended parameters
# Verified when the username is unknown, so both paths cost about the same.
_DUMMY_HASH = _hasher.hash(secrets.token_urlsafe(24))


def now() -> datetime:
    return datetime.now(UTC)


def password_problem(password: str, username: str) -> str | None:
    if not PASSWORD_MIN <= len(password) <= PASSWORD_MAX:
        return f"Password must be {PASSWORD_MIN} to {PASSWORD_MAX} characters."
    if username.lower() in password.lower():
        return "Password must not contain the username."
    if len(set(password)) < 5:
        return "Password is too repetitive."
    return None


def hash_password(password: str) -> str:
    return _hasher.hash(password)


def verify_password(password_hash: str | None, password: str) -> bool:
    try:
        _hasher.verify(password_hash or _DUMMY_HASH, password)
    except (Argon2Error, InvalidHashError):
        return False
    return password_hash is not None


def create_access_token(settings: Settings, user_id: int, session_id: str) -> str:
    issued = now()
    claims = {
        "sub": str(user_id),
        "sid": session_id,
        "iss": ISSUER,
        "aud": AUDIENCE,
        "iat": issued,
        "exp": issued + timedelta(minutes=settings.access_token_minutes),
        "jti": secrets.token_hex(8),
    }
    return jwt.encode(claims, settings.signing_key(), algorithm=ALGORITHM)


def decode_access_token(settings: Settings, token: str) -> dict:
    """Raises jwt.InvalidTokenError. The algorithm is fixed; the token cannot choose it."""
    return jwt.decode(
        token,
        settings.signing_key(),
        algorithms=[ALGORITHM],
        audience=AUDIENCE,
        issuer=ISSUER,
        options={"require": ["sub", "sid", "iss", "aud", "iat", "exp"]},
    )


def new_opaque_token() -> str:
    return secrets.token_urlsafe(32)


def token_hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def keyed_hash(settings: Settings, value: str) -> str:
    """Stable pseudonym for logs and rate limiting; not reversible without the key."""
    key = hmac.new(settings.signing_key().encode(), b"identifier-hash", hashlib.sha256).digest()
    return hmac.new(key, value.encode(), hashlib.sha256).hexdigest()
