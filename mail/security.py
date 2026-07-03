from datetime import UTC, datetime, timedelta
from hashlib import sha256
from secrets import token_urlsafe

import jwt
from passlib.context import CryptContext
from sqlalchemy import select
from sqlalchemy.orm import Session

from mail.config import Settings
from mail.models import RefreshToken, User


DEFAULT_SCOPES = ["mail:accounts", "mail:send", "mail:read", "mail:delete", "mail:sync"]

password_context = CryptContext(schemes=["argon2"], deprecated="auto")


def hash_password(password: str) -> str:
    return password_context.hash(password)


def verify_password(password: str, password_hash: str) -> bool:
    return password_context.verify(password, password_hash)


def hash_token(token: str) -> str:
    return sha256(token.encode("utf-8")).hexdigest()


def create_access_token(user: User, settings: Settings, scopes: list[str] | None = None) -> str:
    expires_at = datetime.now(UTC) + timedelta(minutes=settings.access_token_minutes)
    payload = {
        "sub": str(user.id),
        "email": user.email,
        "scope": " ".join(scopes or DEFAULT_SCOPES),
        "exp": expires_at,
    }
    return jwt.encode(payload, settings.app_secret_key, algorithm="HS256")


def decode_access_token(token: str, settings: Settings) -> dict[str, object]:
    return jwt.decode(token, settings.app_secret_key, algorithms=["HS256"])


def issue_refresh_token(user: User, session: Session, settings: Settings) -> str:
    refresh_token = token_urlsafe(48)
    record = RefreshToken(
        token_hash=hash_token(refresh_token),
        expires_at=datetime.now(UTC) + timedelta(days=settings.refresh_token_days),
        user_id=user.id,
    )
    session.add(record)
    session.commit()
    return refresh_token


def find_user_by_email(session: Session, email: str) -> User | None:
    return session.scalar(select(User).where(User.email == email.lower()))
