from datetime import datetime

from pydantic import BaseModel, EmailStr, Field, model_validator


class UserCreate(BaseModel):
    email: EmailStr
    password: str = Field(min_length=8, max_length=256)


class UserRead(BaseModel):
    id: int
    email: EmailStr

    model_config = {"from_attributes": True}


class TokenResponse(BaseModel):
    access_token: str
    refresh_token: str
    token_type: str = "bearer"
    scope: str


class RefreshTokenRequest(BaseModel):
    refresh_token: str = Field(min_length=1)


class MailboxAccountCreate(BaseModel):
    display_name: str = Field(min_length=1, max_length=120)
    email: EmailStr
    username: str = Field(min_length=1, max_length=320)
    password: str = Field(min_length=1, max_length=512)
    smtp_host: str = Field(min_length=1, max_length=255)
    smtp_port: int = Field(ge=1, le=65535)
    smtp_tls: bool = True
    imap_host: str = Field(min_length=1, max_length=255)
    imap_port: int = Field(ge=1, le=65535)
    imap_tls: bool = True


class MailboxAccountUpdate(BaseModel):
    display_name: str | None = Field(default=None, min_length=1, max_length=120)
    email: EmailStr | None = None
    username: str | None = Field(default=None, min_length=1, max_length=320)
    password: str | None = Field(default=None, min_length=1, max_length=512)
    smtp_host: str | None = Field(default=None, min_length=1, max_length=255)
    smtp_port: int | None = Field(default=None, ge=1, le=65535)
    smtp_tls: bool | None = None
    imap_host: str | None = Field(default=None, min_length=1, max_length=255)
    imap_port: int | None = Field(default=None, ge=1, le=65535)
    imap_tls: bool | None = None


class MailboxAccountRead(BaseModel):
    id: int
    display_name: str
    email: EmailStr
    username: str
    smtp_host: str
    smtp_port: int
    smtp_tls: bool
    imap_host: str
    imap_port: int
    imap_tls: bool

    model_config = {"from_attributes": True}


class MessageSend(BaseModel):
    mailbox_id: int
    to: list[EmailStr] = Field(min_length=1)
    cc: list[EmailStr] = Field(default_factory=list)
    bcc: list[EmailStr] = Field(default_factory=list)
    reply_to: EmailStr | None = None
    subject: str = Field(min_length=1, max_length=500)
    text_body: str | None = None
    html_body: str | None = None

    @model_validator(mode="after")
    def require_at_least_one_body(self) -> "MessageSend":
        # Without at least one body the outbound email would have no content
        # (SmtpSender.send only calls email.set_content() for a provided body).
        if not self.text_body and not self.html_body:
            raise ValueError("At least one of text_body or html_body must be provided")
        return self


class MailboxTestResult(BaseModel):
    ok: bool
    imap_ok: bool
    smtp_ok: bool
    imap_error: str | None = None
    smtp_error: str | None = None


class MessageRead(BaseModel):
    id: int
    mailbox_id: int
    direction: str
    folder: str
    subject: str
    sender: EmailStr
    to: list[EmailStr]
    cc: list[EmailStr]
    bcc: list[EmailStr]
    reply_to: EmailStr | None
    text_body: str | None
    html_body: str | None
    attachments: list["AttachmentRead"] = Field(default_factory=list)
    remote_message_id: str | None = None
    is_deleted: bool = False
    created_at: datetime

    model_config = {"from_attributes": True}


class SyncResponse(BaseModel):
    imported_count: int


class AttachmentRead(BaseModel):
    id: int
    message_id: int
    filename: str
    content_type: str
    size: int

    model_config = {"from_attributes": True}
