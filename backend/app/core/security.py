from datetime import datetime, timedelta, timezone
import hashlib
import hmac
import secrets
from typing import Any
import bcrypt
from jose import JWTError, jwt
from app.core.config import get_settings


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


def new_id(prefix: str) -> str:
    """Generate an opaque prefixed string identifier."""
    return f"{prefix}_{secrets.token_hex(10)}"


def hash_password(password: str) -> str:
    return bcrypt.hashpw(password.encode("utf-8"), bcrypt.gensalt()).decode("utf-8")


def verify_password(password: str, password_hash: str) -> bool:
    try:
        return bcrypt.checkpw(password.encode("utf-8"), password_hash.encode("utf-8"))
    except ValueError:
        return False


def create_access_token(
    *,
    subject: str,
    institution_id: str,
    role: str,
    expires_delta: timedelta | None = None,
) -> str:
    settings = get_settings()
    now = utc_now()
    expire = now + (expires_delta or timedelta(minutes=settings.jwt_expire_minutes))
    payload: dict[str, Any] = {
        "sub": subject,
        "inst": institution_id,
        "role": role,
        "iat": int(now.timestamp()),
        "exp": int(expire.timestamp()),
    }
    return jwt.encode(payload, settings.jwt_secret, algorithm=settings.jwt_algorithm)


def decode_access_token(token: str) -> dict[str, Any] | None:
    settings = get_settings()
    try:
        return jwt.decode(token, settings.jwt_secret, algorithms=[settings.jwt_algorithm])
    except JWTError:
        return None


def create_signed_download_token(resource_type: str, resource_id: str, ttl_seconds: int | None = None) -> tuple[str, int]:
    """Create a short-lived HMAC token authorizing download of a specific private file."""
    settings = get_settings()
    ttl = ttl_seconds or settings.signed_url_ttl_seconds
    exp = int(utc_now().timestamp()) + ttl
    message = f"{resource_type}:{resource_id}:{exp}".encode("utf-8")
    sig = hmac.new(settings.jwt_secret.encode("utf-8"), message, hashlib.sha256).hexdigest()
    return f"{exp}.{sig}", ttl


def verify_signed_download_token(resource_type: str, resource_id: str, token: str) -> bool:
    settings = get_settings()
    try:
        exp_str, sig = token.split(".", 1)
        exp = int(exp_str)
    except ValueError:
        return False
    if exp < int(utc_now().timestamp()):
        return False
    message = f"{resource_type}:{resource_id}:{exp}".encode("utf-8")
    expected_sig = hmac.new(settings.jwt_secret.encode("utf-8"), message, hashlib.sha256).hexdigest()
    return hmac.compare_digest(sig, expected_sig)
