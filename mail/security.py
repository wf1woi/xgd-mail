from datetime import UTC, datetime, timedelta
from hashlib import sha256
from secrets import token_urlsafe

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import Argon2Error, InvalidHash
from sqlalchemy import select
from sqlalchemy.orm import Session

from mail.config import Settings
from mail.models import RefreshToken, User


DEFAULT_SCOPES = ["mail:accounts", "mail:send", "mail:read", "mail:delete", "mail:sync"]

# Password hashing via argon2-cffi (replaces passlib, which is unmaintained and
# uses APIs removed in Python 3.13+). argon2-cffi reads and writes the same
# PHC-string ($argon2id$) format passlib produced, so existing stored password
# hashes continue to verify without any migration.
password_hasher = PasswordHasher()


def hash_password(password: str) -> str:
    return password_hasher.hash(password)


def verify_password(password: str, password_hash: str) -> bool:
    try:
        password_hasher.verify(password_hash, password)
    except (Argon2Error, InvalidHash):
        # Argon2Error covers a wrong password; InvalidHash covers a malformed
        # hash string. Either way the password does not match.
        return False
    return True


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
    # Flush (do not commit) so callers can keep this within the same
    # transaction as related operations (e.g. rotating an old refresh token).
    # The caller is responsible for committing the transaction.
    session.flush()
    return refresh_token


def find_user_by_email(session: Session, email: str) -> User | None:
    return session.scalar(select(User).where(User.email == email.lower()))
