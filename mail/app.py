from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import UTC, datetime
from email.utils import getaddresses, parsedate_to_datetime
import logging
import logging.handlers
import smtplib
from pathlib import Path
from uuid import uuid4

import jwt
from fastapi import Depends, FastAPI, File, HTTPException, Query, Request, Response, UploadFile, status
from fastapi.responses import FileResponse, JSONResponse
from fastapi.security import OAuth2PasswordBearer, OAuth2PasswordRequestForm

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from mail.config import Settings, build_settings
from mail.credentials import CredentialCipher, CredentialDecryptionError
from mail.database import Base, build_engine, build_session_factory, get_session
from mail.mail_transport import ImapSynchronizer, OutboundEmail, SmtpSender
from mail.models import Attachment, MailboxAccount, Message, RefreshToken, User
from mail.schemas import (
    AttachmentRead,
    MailboxAccountCreate,
    MailboxAccountRead,
    MailboxAccountUpdate,
    MailboxTestResult,
    MessageRead,
    MessageSend,
    RefreshTokenRequest,
    SyncResponse,
    TokenResponse,
    UserCreate,
    UserRead,
)
from mail.security import (
    DEFAULT_SCOPES,
    create_access_token,
    decode_access_token,
    find_user_by_email,
    hash_token,
    hash_password,
    issue_refresh_token,
    verify_password,
)

oauth2_scheme = OAuth2PasswordBearer(tokenUrl="/auth/token")
logger = logging.getLogger("mail.api")


IMAP_AUTHENTICATION_FAILED_DETAIL = (
    "IMAP authentication failed. The mailbox provider rejected the mailbox username or "
    "app password. Check that IMAP access is enabled and use the provider's app password "
    "or authorization code."
)

# Maximum allowed attachment size (25 MiB). Enforced before reading the upload
# into memory to prevent unbounded memory consumption / denial of service.
MAX_ATTACHMENT_SIZE = 25 * 1024 * 1024

# Name of the httpOnly cookie that carries the refresh token. Scoped to /auth
# so it is only sent on auth endpoints (token refresh), limiting exposure.
REFRESH_TOKEN_COOKIE_NAME = "refresh_token"

# Custom header that browser clients must send on cookie-authenticated requests
# (e.g. /auth/refresh) to prove the request is intentional, defending against
# CSRF. A cross-origin attacker cannot set custom headers, so even though the
# refresh cookie is sent automatically, the request is rejected without this.
CSRF_HEADER_NAME = "X-CSRF-Protection"
CSRF_HEADER_VALUE = "1"


def configure_logging() -> None:
    """Configure application logging with console and daily rotating file output."""
    log_format = "%(asctime)s | %(levelname)-8s | %(name)s | %(message)s"
    date_format = "%Y-%m-%d %H:%M:%S"
    formatter = logging.Formatter(log_format, datefmt=date_format)

    root_logger = logging.getLogger()
    root_logger.setLevel(logging.INFO)

    # Console handler
    console_handler = logging.StreamHandler()
    console_handler.setFormatter(formatter)
    root_logger.addHandler(console_handler)

    # Daily rotating file handler: log/YYYYMMDD.log
    log_dir = Path("log")
    log_dir.mkdir(parents=True, exist_ok=True)
    file_handler = logging.handlers.TimedRotatingFileHandler(
        filename=log_dir / "app.log",
        when="midnight",
        interval=1,
        backupCount=30,
        encoding="utf-8",
    )
    file_handler.suffix = "%Y%m%d"
    file_handler.namer = lambda name: str(Path(name).parent / (Path(name).suffix[1:] + ".log"))
    file_handler.setFormatter(formatter)
    root_logger.addHandler(file_handler)

    # Silence overly verbose third-party loggers by default.
    logging.getLogger("uvicorn.access").setLevel(logging.WARNING)
    logging.getLogger("httpx").setLevel(logging.WARNING)


def is_imap_authentication_failure(exc: Exception) -> bool:
    message = str(exc).lower()
    return any(
        marker in message
        for marker in (
            "authentication failed",
            "auth failed",
            "authenticate failed",
            "login failed",
            "password not match",
            "invalid credentials",
        )
    )


@dataclass(frozen=True)
class AuthenticatedPrincipal:
    user: User
    scopes: set[str]


def _is_secure_request(request: Request) -> bool:
    """Best-effort detection of whether the inbound request was HTTPS.

    Used to decide whether the Secure flag should be set on the refresh-token
    cookie. We honor the X-Forwarded-Proto header (set by reverse proxies) and
    fall back to the request's own scheme.
    """
    forwarded_proto = request.headers.get("x-forwarded-proto", "").split(",")[0].strip().lower()
    if forwarded_proto:
        return forwarded_proto == "https"
    return request.url.scheme == "https"


def _set_refresh_token_cookie(
    response: Response, refresh_token: str, settings: Settings, request: Request
) -> None:
    """Set the refresh token as an httpOnly, SameSite=Strict cookie.

    The cookie is httpOnly (not readable by JS) and scoped to /auth so it is
    only transmitted on auth endpoints. The Secure flag is set when the request
    arrived over (proxied) HTTPS; in plain-HTTP development the flag is omitted
    so the browser still stores the cookie.
    """
    secure = _is_secure_request(request)
    response.set_cookie(
        REFRESH_TOKEN_COOKIE_NAME,
        refresh_token,
        # Cookie max-age is in seconds; refresh_token_days is in days.
        max_age=settings.refresh_token_days * 24 * 60 * 60,
        path="/auth",
        httponly=True,
        secure=secure,
        samesite="strict",
    )


def _clear_refresh_token_cookie(response: Response) -> None:
    response.delete_cookie(REFRESH_TOKEN_COOKIE_NAME, path="/auth")


def create_app(settings_overrides: dict[str, object] | None = None) -> FastAPI:
    configure_logging()
    dependency_overrides = settings_overrides or {}
    settings = build_settings(settings_overrides)
    engine = build_engine(settings.database_url)
    Base.metadata.create_all(engine)
    session_factory = build_session_factory(engine)

    app = FastAPI(title="xgd-mail", version="0.1.0")
    app.state.settings = settings
    app.state.session_factory = session_factory
    app.state.credential_cipher = CredentialCipher(settings.app_secret_key)
    app.state.smtp_sender = dependency_overrides.get("smtp_sender") or SmtpSender()
    app.state.imap_synchronizer = dependency_overrides.get("imap_synchronizer") or ImapSynchronizer()
    settings.attachment_storage_path.mkdir(parents=True, exist_ok=True)
    logger.info("Application initialized")

    @app.exception_handler(CredentialDecryptionError)
    async def handle_credential_decryption_error(
        _request: Request, exc: CredentialDecryptionError
    ):
        # A stored mailbox password that cannot be decrypted indicates a
        # corrupted row or a rotated/changed app_secret_key. Log the detail
        # server-side and return a generic message to the client.
        logger.exception("Credential decryption failed: %s", exc)
        return JSONResponse(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            content={
                "detail": (
                    "Stored mailbox credentials could not be decrypted. "
                    "Contact an administrator."
                )
            },
        )

    @app.get("/", include_in_schema=False)
    def frontend() -> FileResponse:
        return FileResponse(Path(__file__).with_name("static") / "index.html", media_type="text/html")

    def session_dependency() -> Iterator[Session]:
        yield from get_session(session_factory)

    def authenticated_principal(
        token: str = Depends(oauth2_scheme),
        session: Session = Depends(session_dependency),
    ) -> AuthenticatedPrincipal:
        credentials_error = HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid bearer token",
            headers={"WWW-Authenticate": "Bearer"},
        )
        try:
            payload = decode_access_token(token, settings)
        except jwt.PyJWTError as exc:
            raise credentials_error from exc

        user_id = payload.get("sub")
        if not isinstance(user_id, str) or not user_id.isdigit():
            raise credentials_error

        user = session.get(User, int(user_id))
        if user is None:
            raise credentials_error
        token_scope = payload.get("scope", "")
        scopes = set(token_scope.split()) if isinstance(token_scope, str) else set()
        return AuthenticatedPrincipal(user=user, scopes=scopes)

    def current_user(principal: AuthenticatedPrincipal = Depends(authenticated_principal)) -> User:
        return principal.user

    def require_scope(scope: str):
        def dependency(principal: AuthenticatedPrincipal = Depends(authenticated_principal)) -> User:
            if scope not in principal.scopes:
                raise HTTPException(
                    status_code=status.HTTP_403_FORBIDDEN,
                    detail=f"Missing required scope: {scope}",
                )
            return principal.user

        return dependency

    @app.post("/auth/register", response_model=UserRead, status_code=status.HTTP_201_CREATED)
    def register_user(payload: UserCreate, session: Session = Depends(session_dependency)) -> User:
        logger.info("Registering user email=%s", payload.email)
        existing_user = find_user_by_email(session, payload.email)
        if existing_user is not None:
            logger.warning("Registration failed: email already registered email=%s", payload.email)
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Email already registered")

        user = User(email=payload.email.lower(), password_hash=hash_password(payload.password))
        session.add(user)
        session.commit()
        session.refresh(user)
        logger.info("User registered id=%d email=%s", user.id, user.email)
        return user

    @app.post("/auth/token", response_model=TokenResponse)
    def create_token(
        form: OAuth2PasswordRequestForm = Depends(),
        session: Session = Depends(session_dependency),
        response: Response = None,
        request: Request = None,
    ) -> TokenResponse:
        logger.info("Login attempt email=%s", form.username)
        user = find_user_by_email(session, form.username)
        if user is None or not verify_password(form.password, user.password_hash):
            logger.warning("Login failed: invalid credentials email=%s", form.username)
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Invalid email or password",
                headers={"WWW-Authenticate": "Bearer"},
            )

        requested_scopes = form.scopes or DEFAULT_SCOPES
        invalid_scopes = sorted(set(requested_scopes) - set(DEFAULT_SCOPES))
        if invalid_scopes:
            logger.warning("Login failed: unsupported scopes email=%s scopes=%s", form.username, invalid_scopes)
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Unsupported scopes: {', '.join(invalid_scopes)}",
            )

        access_token = create_access_token(user, settings, requested_scopes)
        refresh_token = issue_refresh_token(user, session, settings)
        session.commit()
        # Issue the refresh token as an httpOnly cookie so it cannot be read by
        # client-side JavaScript (XSS-hardened). It is ALSO returned in the JSON
        # body for non-browser API clients; browser clients rely on the cookie.
        _set_refresh_token_cookie(response, refresh_token, settings, request)
        logger.info("User logged in id=%d email=%s", user.id, user.email)
        return TokenResponse(
            access_token=access_token,
            refresh_token=refresh_token,
            scope=" ".join(requested_scopes),
        )

    @app.post("/auth/refresh", response_model=TokenResponse)
    def refresh_token(
        request: Request,
        response: Response = None,
        payload: RefreshTokenRequest | None = None,
        session: Session = Depends(session_dependency),
    ) -> TokenResponse:
        logger.info("Token refresh attempt")
        # CSRF defence for cookie-authenticated requests: a browser sends the
        # refresh cookie automatically on any cross-site form POST, so when the
        # token is taken from the cookie we require a custom header that a
        # cross-origin attacker cannot set. Clients that pass the token in the
        # JSON body authenticate by possessing the secret token itself and need
        # no CSRF check.
        body_token = payload.refresh_token if payload else None
        cookie_token = request.cookies.get(REFRESH_TOKEN_COOKIE_NAME)
        # Prefer an explicit body token over the cookie: it identifies a
        # non-browser (token-carrying) client.
        refresh_token_value = body_token or cookie_token
        if refresh_token_value is None:
            raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid refresh token")
        used_cookie = cookie_token is not None and body_token is None
        if used_cookie and request.headers.get(CSRF_HEADER_NAME) != CSRF_HEADER_VALUE:
            logger.warning("Token refresh failed: missing CSRF header")
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Missing CSRF protection header")

        token_record = session.scalar(
            select(RefreshToken).where(RefreshToken.token_hash == hash_token(refresh_token_value))
        )
        if token_record is None:
            logger.warning("Token refresh failed: invalid token")
            raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid refresh token")

        expires_at = token_record.expires_at
        if expires_at.tzinfo is None:
            expires_at = expires_at.replace(tzinfo=UTC)
        if expires_at <= datetime.now(UTC):
            logger.warning("Token refresh failed: expired token user_id=%d", token_record.user_id)
            raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Expired refresh token")

        user = session.get(User, token_record.user_id)
        if user is None:
            logger.warning("Token refresh failed: user not found user_id=%d", token_record.user_id)
            raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid refresh token")

        access_token = create_access_token(user, settings, DEFAULT_SCOPES)
        # Rotate atomically: a conditional delete (matched on the token hash)
        # ensures that if two concurrent requests present the same valid token,
        # only the first gets rowcount > 0 and can issue a replacement. The
        # delete of the old token and the insert of the new one are committed
        # together as a single transaction (issue_refresh_token flushes, not
        # commits), so a crash between them can no longer leave the user with
        # no refresh token at all.
        deletion = session.execute(
            delete(RefreshToken).where(RefreshToken.id == token_record.id)
        )
        if deletion.rowcount == 0:
            logger.warning("Token refresh failed: token already used user_id=%d", user.id)
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Refresh token already used or invalid",
            )
        new_refresh_token = issue_refresh_token(user, session, settings)
        session.commit()
        # Rotate the cookie too (the old refresh token is now invalid server-side).
        _set_refresh_token_cookie(response, new_refresh_token, settings, request)
        logger.info("Token refreshed user_id=%d", user.id)
        return TokenResponse(
            access_token=access_token,
            refresh_token=new_refresh_token,
            scope=" ".join(DEFAULT_SCOPES),
        )

    @app.post("/auth/logout", status_code=status.HTTP_204_NO_CONTENT)
    def logout(
        request: Request,
        response: Response = None,
        user: User = Depends(current_user),
        session: Session = Depends(session_dependency),
    ) -> None:
        """Revoke the user's refresh tokens and clear the refresh cookie.

        The access token is stateless (JWT) and cannot be revoked server-side,
        so callers should also discard it client-side; it expires quickly by
        design.
        """
        deleted = session.execute(
            delete(RefreshToken).where(RefreshToken.user_id == user.id)
        ).rowcount
        session.commit()
        _clear_refresh_token_cookie(response)
        logger.info("User logged out id=%d revoked_refresh_tokens=%d", user.id, deleted)

    @app.get("/auth/me", response_model=UserRead)
    def read_current_user(user: User = Depends(current_user)) -> User:
        logger.debug("Reading current user id=%d", user.id)
        return user

    @app.post("/mailboxes", response_model=MailboxAccountRead, status_code=status.HTTP_201_CREATED)
    def create_mailbox_account(
        payload: MailboxAccountCreate,
        user: User = Depends(require_scope("mail:accounts")),
        session: Session = Depends(session_dependency),
    ) -> MailboxAccount:
        logger.info("Creating mailbox account user_id=%d email=%s", user.id, payload.email)
        existing_mailbox = session.scalar(
            select(MailboxAccount).where(
                MailboxAccount.user_id == user.id,
                MailboxAccount.email == payload.email.lower(),
            )
        )
        if existing_mailbox is not None:
            logger.warning(
                "Mailbox account already exists user_id=%d email=%s", user.id, payload.email
            )
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Mailbox account already exists for this user",
            )

        mailbox = MailboxAccount(
            user_id=user.id,
            display_name=payload.display_name,
            email=payload.email.lower(),
            username=payload.username,
            encrypted_password=app.state.credential_cipher.encrypt(payload.password),
            smtp_host=payload.smtp_host,
            smtp_port=payload.smtp_port,
            smtp_tls=payload.smtp_tls,
            imap_host=payload.imap_host,
            imap_port=payload.imap_port,
            imap_tls=payload.imap_tls,
        )
        session.add(mailbox)
        session.commit()
        session.refresh(mailbox)
        logger.info("Mailbox account created id=%d user_id=%d email=%s", mailbox.id, user.id, mailbox.email)
        return mailbox

    @app.get("/mailboxes", response_model=list[MailboxAccountRead])
    def list_mailbox_accounts(
        user: User = Depends(require_scope("mail:accounts")),
        session: Session = Depends(session_dependency),
    ) -> list[MailboxAccount]:
        mailboxes = list(
            session.scalars(
                select(MailboxAccount)
                .where(MailboxAccount.user_id == user.id)
                .order_by(MailboxAccount.id)
            )
        )
        logger.debug("Listed mailbox accounts user_id=%d count=%d", user.id, len(mailboxes))
        return mailboxes

    def read_owned_mailbox(mailbox_id: int, user: User, session: Session) -> MailboxAccount:
        mailbox = session.scalar(
            select(MailboxAccount).where(
                MailboxAccount.id == mailbox_id,
                MailboxAccount.user_id == user.id,
            )
        )
        if mailbox is None:
            logger.warning(
                "Mailbox account not found or access denied mailbox_id=%d user_id=%d", mailbox_id, user.id
            )
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Mailbox account not found")
        return mailbox

    @app.patch("/mailboxes/{mailbox_id}", response_model=MailboxAccountRead)
    def update_mailbox_account(
        mailbox_id: int,
        payload: MailboxAccountUpdate,
        user: User = Depends(require_scope("mail:accounts")),
        session: Session = Depends(session_dependency),
    ) -> MailboxAccount:
        logger.info("Updating mailbox account id=%d user_id=%d", mailbox_id, user.id)
        mailbox = read_owned_mailbox(mailbox_id, user, session)
        changes = payload.model_dump(exclude_unset=True)
        password = changes.pop("password", None)
        if "email" in changes and changes["email"] is not None:
            changes["email"] = str(changes["email"]).lower()
        for field_name, value in changes.items():
            setattr(mailbox, field_name, value)
        if password is not None:
            mailbox.encrypted_password = app.state.credential_cipher.encrypt(password)
        session.commit()
        session.refresh(mailbox)
        logger.info("Mailbox account updated id=%d user_id=%d email=%s", mailbox.id, user.id, mailbox.email)
        return mailbox

    @app.delete("/mailboxes/{mailbox_id}", status_code=status.HTTP_204_NO_CONTENT)
    def delete_mailbox_account(
        mailbox_id: int,
        user: User = Depends(require_scope("mail:accounts")),
        session: Session = Depends(session_dependency),
    ) -> None:
        logger.info("Deleting mailbox account id=%d user_id=%d", mailbox_id, user.id)
        mailbox = read_owned_mailbox(mailbox_id, user, session)
        # Collect the physical attachment files belonging to this mailbox's
        # messages BEFORE the bulk delete(Message) below. The bulk delete bypasses
        # ORM cascades, so without this the files would be orphaned on disk
        # indefinitely (the DB-side FK ondelete=CASCADE removes the Attachment
        # rows but not the files). Collect first because after the delete the
        # storage_path values are gone.
        attachment_paths = session.scalars(
            select(Attachment.storage_path).join(
                Message, Attachment.message_id == Message.id
            ).where(
                Message.user_id == user.id,
                Message.mailbox_account_id == mailbox.id,
            )
        ).all()
        deleted_messages = session.execute(
            delete(Message).where(
                Message.user_id == user.id,
                Message.mailbox_account_id == mailbox.id,
            )
        ).rowcount
        session.delete(mailbox)
        session.commit()
        # Best-effort cleanup of the now-orphaned attachment files. Errors are
        # logged but do not fail the request, since the DB rows are already gone.
        for storage_path in attachment_paths:
            try:
                Path(storage_path).unlink(missing_ok=True)
            except OSError:
                logger.warning("Failed to remove attachment file path=%s", storage_path)
        logger.info(
            "Mailbox account deleted id=%d user_id=%d email=%s deleted_messages=%d",
            mailbox_id,
            user.id,
            mailbox.email,
            deleted_messages,
        )

    @app.post("/mailboxes/test", response_model=MailboxTestResult)
    def test_mailbox_account(
        payload: MailboxAccountCreate,
        user: User = Depends(require_scope("mail:accounts")),
    ) -> MailboxTestResult:
        logger.info(
            "Testing mailbox connection user_id=%d imap=%s:%d smtp=%s:%d",
            user.id,
            payload.imap_host,
            payload.imap_port,
            payload.smtp_host,
            payload.smtp_port,
        )
        with ThreadPoolExecutor(max_workers=2) as executor:
            imap_future = executor.submit(_test_imap, payload, payload.password)
            smtp_future = executor.submit(_test_smtp, payload, payload.password)
            imap_error = imap_future.result()
            smtp_error = smtp_future.result()
        ok = imap_error is None and smtp_error is None
        if ok:
            logger.info("Mailbox connection test succeeded user_id=%d", user.id)
        else:
            logger.warning(
                "Mailbox connection test failed user_id=%d imap_ok=%s smtp_ok=%s",
                user.id,
                imap_error is None,
                smtp_error is None,
            )
        return MailboxTestResult(
            ok=ok,
            imap_ok=imap_error is None,
            smtp_ok=smtp_error is None,
            imap_error=imap_error,
            smtp_error=smtp_error,
        )

    @app.post("/mailboxes/{mailbox_id}/test", response_model=MailboxTestResult)
    def test_saved_mailbox_account(
        mailbox_id: int,
        user: User = Depends(require_scope("mail:accounts")),
        session: Session = Depends(session_dependency),
    ) -> MailboxTestResult:
        logger.info("Testing saved mailbox account id=%d user_id=%d", mailbox_id, user.id)
        mailbox = read_owned_mailbox(mailbox_id, user, session)
        password = app.state.credential_cipher.decrypt(mailbox.encrypted_password)
        with ThreadPoolExecutor(max_workers=2) as executor:
            imap_future = executor.submit(_test_imap, mailbox, password)
            smtp_future = executor.submit(_test_smtp, mailbox, password)
            imap_error = imap_future.result()
            smtp_error = smtp_future.result()
        ok = imap_error is None and smtp_error is None
        if ok:
            logger.info("Saved mailbox account test succeeded id=%d user_id=%d", mailbox_id, user.id)
        else:
            logger.warning(
                "Saved mailbox account test failed id=%d user_id=%d imap_ok=%s smtp_ok=%s",
                mailbox_id,
                user.id,
                imap_error is None,
                smtp_error is None,
            )
        return MailboxTestResult(
            ok=ok,
            imap_ok=imap_error is None,
            smtp_ok=smtp_error is None,
            imap_error=imap_error,
            smtp_error=smtp_error,
        )

    def _test_imap(mailbox, password: str) -> str | None:
        try:
            app.state.imap_synchronizer.test_connection(mailbox, password)
        except Exception as exc:
            if is_imap_authentication_failure(exc):
                return IMAP_AUTHENTICATION_FAILED_DETAIL
            return f"IMAP connection failed: {exc}"
        return None

    def _test_smtp(mailbox, password: str) -> str | None:
        try:
            app.state.smtp_sender.test_connection(
                mailbox.smtp_host,
                mailbox.smtp_port,
                mailbox.smtp_tls,
                mailbox.username,
                password,
            )
        except smtplib.SMTPAuthenticationError as exc:
            return (
                f"SMTP authentication failed ({exc.smtp_code} {exc.smtp_error}). "
                "Check the SMTP username and app password/authorization code, "
                "and ensure SMTP service is enabled."
            )
        except Exception as exc:
            return f"SMTP connection failed: {exc}"
        return None

    def _save_message_with_attachments(
        message: Message, inbound: InboundEmail, user: User, session: Session, settings: Settings
    ) -> None:
        session.add(message)
        session.commit()
        session.refresh(message)
        _save_attachments(message, inbound, user, session, settings)

    def _save_attachments(
        message: Message, inbound: InboundEmail, user: User, session: Session, settings: Settings
    ) -> None:
        for attachment in inbound.attachments:
            message_dir = settings.attachment_storage_path / str(user.id) / str(message.id)
            message_dir.mkdir(parents=True, exist_ok=True)
            storage_name = f"{uuid4().hex}-{Path(attachment.filename).name}"
            storage_path = message_dir / storage_name
            storage_path.write_bytes(attachment.content)
            session.add(
                Attachment(
                    user_id=user.id,
                    message_id=message.id,
                    filename=Path(attachment.filename).name,
                    content_type=attachment.content_type,
                    size=len(attachment.content),
                    storage_path=str(storage_path),
                )
            )
        session.commit()

    def _update_message(
        message: Message, inbound: InboundEmail, user: User, session: Session, settings: Settings
    ) -> None:
        message.subject = inbound.subject
        message.sender = inbound.sender
        message.to_recipients = inbound.to
        message.cc_recipients = inbound.cc
        message.bcc_recipients = inbound.bcc
        message.reply_to = inbound.reply_to
        message.text_body = inbound.text_body
        message.html_body = inbound.html_body
        message.created_at = _parse_inbound_date(inbound.date)
        # Snapshot the old attachments (files + rows) so we can remove them
        # only AFTER the new attachments have been written and committed.
        old_attachments = list(message.attachments)
        # Persist the new attachment files + rows first. _save_attachments
        # commits, so if it raises midway the old attachments are still intact
        # (the message keeps its existing attachments rather than ending up
        # with none). The trade-off is a brief window where both old and new
        # attachments coexist, which is recoverable, unlike losing them all.
        _save_attachments(message, inbound, user, session, settings)
        for attachment in old_attachments:
            session.delete(attachment)
        session.commit()
        for attachment in old_attachments:
            try:
                Path(attachment.storage_path).unlink(missing_ok=True)
            except OSError:
                logger.warning("Failed to remove old attachment file path=%s", attachment.storage_path)

    @app.post("/mailboxes/{mailbox_id}/sync", response_model=SyncResponse)
    def synchronise_mailbox_account(
        mailbox_id: int,
        force: bool = False,
        recover_deleted: bool = False,
        limit: int = Query(50, ge=0, le=10000),
        user: User = Depends(require_scope("mail:sync")),
        session: Session = Depends(session_dependency),
    ) -> SyncResponse:
        logger.info(
            "Starting mailbox sync mailbox_id=%d user_id=%d limit=%s force=%s recover_deleted=%s",
            mailbox_id,
            user.id,
            "all" if limit == 0 else limit,
            force,
            recover_deleted,
        )
        mailbox = read_owned_mailbox(mailbox_id, user, session)
        password = app.state.credential_cipher.decrypt(mailbox.encrypted_password)
        effective_limit = limit if limit > 0 else None
        try:
            inbound_messages = app.state.imap_synchronizer.fetch_latest(mailbox, password, limit=effective_limit)
        except Exception as exc:
            logger.exception(
                "Mailbox sync failed mailbox_id=%d user_id=%d error=%s", mailbox_id, user.id, exc
            )
            if is_imap_authentication_failure(exc):
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail=IMAP_AUTHENTICATION_FAILED_DETAIL,
                ) from exc
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail=(
                    "IMAP synchronisation failed. Check the mailbox IMAP host, port, TLS setting, "
                    "username, and app password."
                ),
            ) from exc

        imported_count = 0
        fetched_count = len(inbound_messages)
        for inbound in inbound_messages:
            existing_message = session.scalar(
                select(Message).where(
                    Message.mailbox_account_id == mailbox.id,
                    Message.remote_message_id == inbound.remote_message_id,
                )
            )
            if existing_message is not None:
                if force:
                    if existing_message.is_deleted:
                        if not recover_deleted:
                            continue
                        existing_message.is_deleted = False
                        existing_message.folder = "inbox"
                    _update_message(existing_message, inbound, user, session, settings)
                    imported_count += 1
                continue

            message = Message(
                user_id=user.id,
                mailbox_account_id=mailbox.id,
                direction="incoming",
                folder="inbox",
                subject=inbound.subject,
                sender=inbound.sender,
                to_recipients=inbound.to,
                cc_recipients=inbound.cc,
                bcc_recipients=inbound.bcc,
                reply_to=inbound.reply_to,
                text_body=inbound.text_body,
                html_body=inbound.html_body,
                remote_message_id=inbound.remote_message_id,
                created_at=_parse_inbound_date(inbound.date),
            )
            _save_message_with_attachments(message, inbound, user, session, settings)
            imported_count += 1

        logger.info(
            "Mailbox sync completed mailbox_id=%d user_id=%d fetched=%d imported=%d",
            mailbox_id,
            user.id,
            fetched_count,
            imported_count,
        )
        return SyncResponse(imported_count=imported_count)

    def _extract_email_addresses(values: list[str]) -> list[str]:
        return [addr for _name, addr in getaddresses(values) if addr]

    def _parse_inbound_date(date_header: str | None) -> datetime:
        if date_header:
            try:
                parsed = parsedate_to_datetime(date_header)
                if parsed.tzinfo is None:
                    parsed = parsed.replace(tzinfo=UTC)
                return parsed
            except Exception:
                pass
        return datetime.now(UTC)

    def message_response(message: Message) -> MessageRead:
        return MessageRead(
            id=message.id,
            mailbox_id=message.mailbox_account_id,
            direction=message.direction,
            folder=message.folder,
            subject=message.subject,
            sender=message.sender,
            to=_extract_email_addresses(message.to_recipients or []),
            cc=_extract_email_addresses(message.cc_recipients or []),
            bcc=_extract_email_addresses(message.bcc_recipients or []),
            reply_to=message.reply_to,
            text_body=message.text_body,
            html_body=message.html_body,
            attachments=[
                AttachmentRead(
                    id=attachment.id,
                    message_id=attachment.message_id,
                    filename=attachment.filename,
                    content_type=attachment.content_type,
                    size=attachment.size,
                )
                for attachment in message.attachments
            ],
            remote_message_id=message.remote_message_id,
            is_deleted=message.is_deleted,
            created_at=message.created_at,
        )

    def read_owned_message(message_id: int, user: User, session: Session) -> Message:
        message = session.scalar(
            select(Message).where(
                Message.id == message_id,
                Message.user_id == user.id,
                Message.is_deleted.is_(False),
            )
        )
        if message is None:
            logger.warning(
                "Message not found or access denied message_id=%d user_id=%d", message_id, user.id
            )
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Message not found")
        return message

    @app.post("/messages/send", response_model=MessageRead, status_code=status.HTTP_201_CREATED)
    def send_message(
        payload: MessageSend,
        user: User = Depends(require_scope("mail:send")),
        session: Session = Depends(session_dependency),
    ) -> MessageRead:
        logger.info(
            "Sending message user_id=%d mailbox_id=%d to=%s subject=%r",
            user.id,
            payload.mailbox_id,
            payload.to,
            payload.subject,
        )
        mailbox = read_owned_mailbox(payload.mailbox_id, user, session)
        mailbox_password = app.state.credential_cipher.decrypt(mailbox.encrypted_password)
        outbound_email = OutboundEmail(
            smtp_host=mailbox.smtp_host,
            smtp_port=mailbox.smtp_port,
            smtp_tls=mailbox.smtp_tls,
            username=mailbox.username,
            password=mailbox_password,
            sender=mailbox.email,
            to=[str(address) for address in payload.to],
            cc=[str(address) for address in payload.cc],
            bcc=[str(address) for address in payload.bcc],
            reply_to=str(payload.reply_to) if payload.reply_to else None,
            subject=payload.subject,
            text_body=payload.text_body,
            html_body=payload.html_body,
        )

        try:
            app.state.smtp_sender.send(outbound_email)
        except smtplib.SMTPAuthenticationError as exc:
            logger.exception(
                "SMTP authentication failed user_id=%d mailbox_id=%d host=%s:%d username=%s",
                user.id,
                mailbox.id,
                mailbox.smtp_host,
                mailbox.smtp_port,
                mailbox.username,
            )
            detail = (
                f"SMTP authentication failed ({exc.smtp_code} {exc.smtp_error}). "
                "Check that the SMTP username and app password/authorization code are correct, "
                "and that SMTP service is enabled for this mailbox."
            )
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=detail) from exc
        except smtplib.SMTPRecipientsRefused as exc:
            logger.error("SMTP recipient refused user_id=%d mailbox_id=%d error=%s", user.id, mailbox.id, exc)
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Recipient address rejected by the SMTP server.",
            ) from exc
        except smtplib.SMTPSenderRefused as exc:
            logger.error("SMTP sender refused user_id=%d mailbox_id=%d error=%s", user.id, mailbox.id, exc)
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Sender address refused by the SMTP server.",
            ) from exc
        except smtplib.SMTPException as exc:
            logger.exception("SMTP send failed user_id=%d mailbox_id=%d", user.id, mailbox.id)
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail="SMTP send failed. See server logs for details.",
            ) from exc
        except Exception as exc:
            logger.exception("SMTP send failed user_id=%d mailbox_id=%d", user.id, mailbox.id)
            raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail="SMTP send failed. See server logs for details.") from exc

        message = Message(
            user_id=user.id,
            mailbox_account_id=mailbox.id,
            direction="sent",
            folder="sent",
            subject=payload.subject,
            sender=mailbox.email,
            to_recipients=[str(address) for address in payload.to],
            cc_recipients=[str(address) for address in payload.cc],
            bcc_recipients=[str(address) for address in payload.bcc],
            reply_to=str(payload.reply_to) if payload.reply_to else None,
            text_body=payload.text_body,
            html_body=payload.html_body,
        )
        session.add(message)
        session.commit()
        session.refresh(message)
        logger.info("Message sent id=%d user_id=%d mailbox_id=%d", message.id, user.id, mailbox.id)
        return message_response(message)

    @app.get("/messages", response_model=list[MessageRead])
    def list_messages(
        mailbox_id: int | None = None,
        user: User = Depends(require_scope("mail:read")),
        session: Session = Depends(session_dependency),
    ) -> list[MessageRead]:
        logger.debug("Listing messages user_id=%d mailbox_id=%s", user.id, mailbox_id)
        conditions = [Message.user_id == user.id, Message.is_deleted.is_(False)]
        if mailbox_id is not None:
            read_owned_mailbox(mailbox_id, user, session)
            conditions.append(Message.mailbox_account_id == mailbox_id)
        messages = session.scalars(select(Message).where(*conditions).order_by(Message.created_at.desc()))
        result = [message_response(message) for message in messages]
        logger.debug("Listed messages user_id=%d count=%d", user.id, len(result))
        return result

    @app.get("/messages/{message_id}", response_model=MessageRead)
    def read_message(
        message_id: int,
        user: User = Depends(require_scope("mail:read")),
        session: Session = Depends(session_dependency),
    ) -> MessageRead:
        logger.debug("Reading message message_id=%d user_id=%d", message_id, user.id)
        return message_response(read_owned_message(message_id, user, session))

    @app.delete("/messages/{message_id}", status_code=status.HTTP_204_NO_CONTENT)
    def delete_message(
        message_id: int,
        remote: bool = False,
        user: User = Depends(require_scope("mail:delete")),
        session: Session = Depends(session_dependency),
    ) -> None:
        logger.info("Deleting message message_id=%d user_id=%d remote=%s", message_id, user.id, remote)
        message = read_owned_message(message_id, user, session)
        if remote:
            mailbox = read_owned_mailbox(message.mailbox_account_id, user, session)
            if message.remote_message_id is None:
                logger.warning(
                    "Remote deletion failed: message has no remote identity message_id=%d", message_id
                )
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail="Message has no remote identity",
                )
            password = app.state.credential_cipher.decrypt(mailbox.encrypted_password)
            try:
                app.state.imap_synchronizer.delete_remote(mailbox, password, message.remote_message_id)
                logger.info(
                    "Remote message deleted message_id=%d remote_message_id=%s",
                    message_id,
                    message.remote_message_id,
                )
            except Exception as exc:
                logger.exception(
                    "Remote deletion failed message_id=%d remote_message_id=%s",
                    message_id,
                    message.remote_message_id,
                )
                raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail="Remote deletion failed") from exc
        message.is_deleted = True
        session.commit()
        logger.info("Message marked as deleted message_id=%d user_id=%d", message_id, user.id)

    @app.post(
        "/messages/{message_id}/attachments",
        response_model=AttachmentRead,
        status_code=status.HTTP_201_CREATED,
    )
    def upload_attachment(
        message_id: int,
        file: UploadFile = File(...),
        user: User = Depends(require_scope("mail:send")),
        session: Session = Depends(session_dependency),
    ) -> Attachment:
        logger.info(
            "Uploading attachment message_id=%d user_id=%d filename=%s", message_id, user.id, file.filename
        )
        message = read_owned_message(message_id, user, session)
        # Read at most MAX_ATTACHMENT_SIZE + 1 bytes so we can detect oversized
        # uploads without loading an arbitrary amount of data into memory.
        content = file.file.read(MAX_ATTACHMENT_SIZE + 1)
        if len(content) > MAX_ATTACHMENT_SIZE:
            logger.warning(
                "Attachment too large message_id=%d user_id=%d filename=%s size=%d",
                message_id,
                user.id,
                file.filename,
                len(content),
            )
            raise HTTPException(
                status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
                detail=f"Attachment exceeds the maximum allowed size of {MAX_ATTACHMENT_SIZE} bytes.",
            )
        message_dir = settings.attachment_storage_path / str(user.id) / str(message.id)
        message_dir.mkdir(parents=True, exist_ok=True)
        storage_name = f"{uuid4().hex}-{Path(file.filename or 'attachment').name}"
        storage_path = message_dir / storage_name
        storage_path.write_bytes(content)

        attachment = Attachment(
            user_id=user.id,
            message_id=message.id,
            filename=Path(file.filename or "attachment").name,
            content_type=file.content_type or "application/octet-stream",
            size=len(content),
            storage_path=str(storage_path),
        )
        session.add(attachment)
        session.commit()
        session.refresh(attachment)
        logger.info("Attachment uploaded id=%d message_id=%d size=%d", attachment.id, message_id, attachment.size)
        return attachment

    @app.get("/attachments/{attachment_id}")
    def download_attachment(
        attachment_id: int,
        user: User = Depends(require_scope("mail:read")),
        session: Session = Depends(session_dependency),
    ) -> FileResponse:
        logger.debug("Downloading attachment id=%d user_id=%d", attachment_id, user.id)
        attachment = session.scalar(
            select(Attachment).where(
                Attachment.id == attachment_id,
                Attachment.user_id == user.id,
            )
        )
        if attachment is None:
            logger.warning(
                "Attachment not found or access denied id=%d user_id=%d", attachment_id, user.id
            )
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Attachment not found")
        storage_path = Path(attachment.storage_path)
        if not storage_path.exists():
            logger.error("Attachment file missing id=%d path=%s", attachment_id, storage_path)
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Attachment file not found")
        return FileResponse(
            storage_path,
            media_type=attachment.content_type,
            filename=attachment.filename,
        )

    return app
