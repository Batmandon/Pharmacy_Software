from datetime import datetime, timedelta, timezone
from enum import Enum

import jwt
from fastapi import HTTPException, status

from config import ALGORITHM, SECRET_KEY

if not SECRET_KEY:
    raise RuntimeError("SECRET_KEY env var is required")


class TokenType(str, Enum):
    access = "access"
    refresh = "refresh"
    password_reset = "password_reset"


ACCESS_TTL = timedelta(minutes=15)
REFRESH_TTL = timedelta(days=7)
RESET_TTL = timedelta(minutes=5)


def _encode_token(data: dict, ttl: timedelta, token_type: TokenType) -> str:
    # Build standard JWT timestamp/type claims and sign with the configured algorithm.
    try:
        payload = data.copy()
        now = datetime.now(timezone.utc)
        payload.update({"iat": now, "exp": now + ttl, "token_type": token_type.value})
        return jwt.encode(payload, SECRET_KEY, algorithm=ALGORITHM)
    except Exception as exc:
        raise HTTPException(status.HTTP_500_INTERNAL_SERVER_ERROR, f"{token_type.value} token creation failed") from exc


def create_access_token(data: dict) -> str:
    return _encode_token(data, ACCESS_TTL, TokenType.access)


def create_refresh_token(data: dict) -> str:
    return _encode_token(data, REFRESH_TTL, TokenType.refresh)


def create_reset_token(email: str) -> str:
    # Issue a short-lived JWT authorizing a password reset for the normalized email.
    return _encode_token({"sub": email.strip().lower()}, RESET_TTL, TokenType.password_reset)


def decode_token(token: str, expected_type: TokenType | str) -> dict:
    # Verify signature, expiration, and token_type (accepting either TokenType or raw str).
    expected_value = expected_type.value if isinstance(expected_type, TokenType) else expected_type
    try:
        payload = jwt.decode(token, SECRET_KEY, algorithms=[ALGORITHM])
    except jwt.ExpiredSignatureError:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Token expired")
    except jwt.InvalidTokenError:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Invalid token")
    if payload.get("token_type") != expected_value:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Wrong token type")
    return payload
