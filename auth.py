from http.cookies import SimpleCookie
from typing import Optional
import hashlib
import hmac
import secrets
from config import COOKIE_AUTH, SESSIONS
from db import get_user_with_role


def hash_password(password: str) -> str:
    """Хеширует пароль со случайной солью."""
    salt = secrets.token_hex(16)
    digest = hashlib.pbkdf2_hmac(
        "sha256", password.encode("utf-8"), salt.encode("utf-8"), 120_000
    )
    return f"pbkdf2_sha256${salt}${digest.hex()}"


def verify_password(password: str, stored_password: str) -> bool:
    """Проверяет пароль по хешу или исходному значению из сидов."""
    if stored_password.startswith("pbkdf2_sha256$"):
        parts = stored_password.split("$", 2)
        if len(parts) != 3:
            return False
        _, salt, expected_hex = parts
        actual_hex = hashlib.pbkdf2_hmac(
            "sha256", password.encode("utf-8"), salt.encode("utf-8"), 120_000
        ).hex()
        return hmac.compare_digest(actual_hex, expected_hex)
    return hmac.compare_digest(password, stored_password)


def create_session(user_id: int) -> str:
    """Создаёт токен сессии для пользователя."""
    token = secrets.token_hex(24)
    SESSIONS[token] = user_id
    return token


def destroy_session(headers) -> None:
    """Удаляет текущую сессию из памяти."""
    cookie_header = headers.get("Cookie")
    if not cookie_header:
        return
    cookie = SimpleCookie()
    cookie.load(cookie_header)
    morsel = cookie.get(COOKIE_AUTH)
    if morsel and morsel.value in SESSIONS:
        del SESSIONS[morsel.value]


def get_current_user(headers) -> Optional[dict]:
    """Возвращает авторизованного пользователя по cookie сессии."""
    cookie_header = headers.get("Cookie")
    if not cookie_header:
        return None
    cookie = SimpleCookie()
    cookie.load(cookie_header)
    morsel = cookie.get(COOKIE_AUTH)
    if morsel is None:
        return None

    user_id = SESSIONS.get(morsel.value)
    if not user_id:
        return None
    return get_user_with_role(user_id)