import hashlib
import hmac
import secrets
import time

from app.config import settings

AUTH_COOKIE_NAME = "sb_auth"
SESSION_TTL_SECONDS = 60 * 60 * 24 * 30  # 30 days


def is_password_enabled() -> bool:
    return bool(settings.app_password)


def verify_password(candidate: str) -> bool:
    if not is_password_enabled():
        return True
    return secrets.compare_digest(candidate, settings.app_password)


def _signing_key() -> bytes:
    return hashlib.sha256(f"second-brain:{settings.app_password}".encode("utf-8")).digest()


def create_session_token() -> str:
    expires_at = int(time.time()) + SESSION_TTL_SECONDS
    payload = str(expires_at)
    sig = hmac.new(_signing_key(), payload.encode("utf-8"), hashlib.sha256).hexdigest()
    return f"{payload}.{sig}"


def verify_session_token(token: str) -> bool:
    if not is_password_enabled():
        return True
    if not token or "." not in token:
        return False
    payload, sig = token.split(".", 1)
    if not payload.isdigit():
        return False
    if int(payload) < int(time.time()):
        return False
    expected = hmac.new(_signing_key(), payload.encode("utf-8"), hashlib.sha256).hexdigest()
    return secrets.compare_digest(sig, expected)
