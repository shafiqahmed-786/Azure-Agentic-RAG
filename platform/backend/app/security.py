"""Password hashing (bcrypt directly: hashpw/gensalt/checkpw) and JWT (PyJWT).

Direct bcrypt is used deliberately: passlib 1.7.4/1.9.5 + bcrypt 5.x raises
AttributeError on ``bcrypt.__about__``. No passlib import anywhere here.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

import bcrypt
import jwt

from app.config import get_settings


def get_password_hash(password: str) -> str:
    return bcrypt.hashpw(password.encode("utf-8"), bcrypt.gensalt()).decode("utf-8")


def verify_password(plain: str, hashed: str) -> bool:
    try:
        return bcrypt.checkpw(plain.encode("utf-8"), hashed.encode("utf-8"))
    except Exception:
        return False


def _encode(payload: dict, expires: timedelta) -> str:
    s = get_settings()
    now = datetime.now(timezone.utc)
    data = {**payload, "iat": now, "exp": now + expires}
    return jwt.encode(data, s.SECRET_KEY, algorithm=s.JWT_ALGORITHM)


def create_access_token(subject: str) -> str:
    return _encode({"sub": subject, "type": "access"}, timedelta(minutes=get_settings().ACCESS_TOKEN_EXPIRE_MINUTES))


def create_refresh_token(subject: str) -> str:
    return _encode({"sub": subject, "type": "refresh"}, timedelta(days=get_settings().REFRESH_TOKEN_EXPIRE_DAYS))


def decode_token(token: str) -> dict:
    s = get_settings()
    return jwt.decode(token, s.SECRET_KEY, algorithms=[s.JWT_ALGORITHM])
