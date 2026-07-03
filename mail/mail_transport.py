from base64 import b64encode
from dataclasses import dataclass, field
from email import policy
from email.message import EmailMessage
from email.parser import BytesParser
from email.utils import getaddresses
import imaplib
import smtplib


@dataclass(frozen=True)
class OutboundEmail:
    smtp_host: str
    smtp_port: int
    smtp_tls: bool
    username: str
    password: str
    sender: str
    to: list[str]
    cc: list[str]
    bcc: list[str]
    reply_to: str | None
    subject: str
    text_body: str | None
    html_body: str | None


@dataclass(frozen=True)
class InboundAttachment:
    filename: str
    content_type: str
    content: bytes
    content_id: str | None = None
    inline: bool = False


@dataclass(frozen=True)
class InboundEmail:
    remote_message_id: str
    sender: str
    to: list[str]
    cc: list[str]
    bcc: list[str]
    reply_to: str | None
    subject: str
    text_body: str | None
    html_body: str | None
    date: str | None = None
    attachments: list[InboundAttachment] = field(default_factory=list)


def _imap_client(host: str, port: int, use_tls: bool, timeout: float = 30):
    """Create an IMAP client, automatically choosing SSL or STARTTLS by port."""
    if use_tls and port == 993:
        return imaplib.IMAP4_SSL(host, port, timeout=timeout)
    if use_tls and port == 143:
        imap = imaplib.IMAP4(host, port, timeout=timeout)
        imap.starttls()
        return imap
    return imaplib.IMAP4(host, port, timeout=timeout)


class SmtpSender:
    def send(self, message: OutboundEmail) -> None:
        email = EmailMessage()
        email["From"] = message.sender
        email["To"] = ", ".join(message.to)
        if message.cc:
            email["Cc"] = ", ".join(message.cc)
        if message.reply_to:
            email["Reply-To"] = message.reply_to
        email["Subject"] = message.subject

        if message.text_body:
            email.set_content(message.text_body)
        if message.html_body:
            if message.text_body:
                email.add_alternative(message.html_body, subtype="html")
            else:
                email.set_content(message.html_body, subtype="html")

        recipients = [*message.to, *message.cc, *message.bcc]
        with _smtp_client(message.smtp_host, message.smtp_port, message.smtp_tls) as smtp:
            _smtp_login(smtp, message.username, message.password)
            smtp.send_message(email, to_addrs=recipients)

    def test_connection(
        self, host: str, port: int, use_tls: bool, username: str, password: str, timeout: float = 8
    ) -> None:
        # Pass the timeout into _smtp_client so the initial TCP connect + TLS
        # handshake is also bounded (setting smtp.timeout afterwards only
        # affects subsequent socket operations, not the connection itself).
        with _smtp_client(host, port, use_tls, timeout=timeout) as smtp:
            _smtp_login(smtp, username, password)


class ImapSynchronizer:
    def _parse_message(self, raw_message: bytes, message_id: bytes) -> InboundEmail:
        parsed = BytesParser(policy=policy.default).parsebytes(raw_message)
        text_body: str | None = None
        html_body: str | None = None
        attachments: list[InboundAttachment] = []
        inline_cid_map: dict[str, str] = {}

        if parsed.is_multipart():
            for part in parsed.walk():
                if part.is_multipart():
                    continue
                content_type = part.get_content_type()
                content_disposition = part.get_content_disposition() or ""
                filename = part.get_filename()
                # Strip only a single enclosing pair of angle brackets from the
                # Content-ID (e.g. "<image1>" -> "image1"). Using str.strip("<>")
                # would also remove extra leading/trailing brackets, corrupting
                # Content-IDs such as "<<weird-id>>" -> "weird-id".
                raw_content_id = (part.get("Content-ID") or "").strip()
                if raw_content_id.startswith("<") and raw_content_id.endswith(">"):
                    content_id = raw_content_id[1:-1]
                else:
                    content_id = raw_content_id
                payload = part.get_payload(decode=True) or b""

                is_inline = (
                    "inline" in content_disposition
                    or (content_id and content_type.startswith("image/"))
                )
                is_attachment = "attachment" in content_disposition or filename

                if is_inline:
                    if content_id:
                        data_uri = f"data:{content_type};base64,{b64encode(payload).decode('ascii')}"
                        inline_cid_map[content_id] = data_uri
                    attachments.append(
                        InboundAttachment(
                            filename=filename or content_id or "inline-image",
                            content_type=content_type,
                            content=payload,
                            content_id=content_id or None,
                            inline=True,
                        )
                    )
                    continue

                if is_attachment:
                    attachments.append(
                        InboundAttachment(
                            filename=filename or "attachment",
                            content_type=content_type,
                            content=payload,
                            content_id=content_id or None,
                        )
                    )
                    continue

                if content_type == "text/plain" and text_body is None:
                    text_body = part.get_content()
                if content_type == "text/html" and html_body is None:
                    html_body = part.get_content()
        elif parsed.get_content_type() == "text/html":
            html_body = parsed.get_content()
        else:
            text_body = parsed.get_content()

        if html_body and inline_cid_map:
            for cid, data_uri in inline_cid_map.items():
                html_body = html_body.replace(f"cid:{cid}", data_uri)
                # Some clients reference only the file-name portion before @.
                if "@" in cid:
                    html_body = html_body.replace(f'cid:{cid.split("@")[0]}', data_uri)

        return InboundEmail(
            remote_message_id=message_id.decode("utf-8"),
            sender=str(parsed.get("From", "")),
            to=_split_header(parsed.get("To")),
            cc=_split_header(parsed.get("Cc")),
            bcc=[],
            reply_to=str(parsed.get("Reply-To")) if parsed.get("Reply-To") else None,
            subject=str(parsed.get("Subject", "")),
            text_body=text_body,
            html_body=html_body,
            date=str(parsed.get("Date")) if parsed.get("Date") else None,
            attachments=attachments,
        )

    def fetch_latest(self, mailbox, password: str, limit: int | None) -> list[InboundEmail]:
        with _imap_client(mailbox.imap_host, mailbox.imap_port, mailbox.imap_tls) as imap:
            _imap_login(imap, mailbox.username, password)
            imap.select("INBOX")
            status, search_data = imap.search(None, "ALL")
            if status != "OK" or not search_data:
                return []

            all_ids = search_data[0].split()
            message_ids = all_ids[-limit:] if limit is not None else all_ids
            messages: list[InboundEmail] = []
            for message_id in message_ids:
                fetch_status, fetch_data = imap.fetch(message_id, "(RFC822)")
                if fetch_status != "OK":
                    continue
                raw_message = next(
                    part[1] for part in fetch_data if isinstance(part, tuple) and len(part) > 1
                )
                messages.append(self._parse_message(raw_message, message_id))
            return messages

    def test_connection(self, mailbox, password: str, timeout: float = 8) -> None:
        # Use a shorter timeout for the quick connectivity/login check.
        with _imap_client(mailbox.imap_host, mailbox.imap_port, mailbox.imap_tls, timeout=timeout) as imap:
            _imap_login(imap, mailbox.username, password)

    def delete_remote(self, mailbox, password: str, remote_message_id: str) -> None:
        # remote_message_id is interpolated into an IMAP STORE command, so it
        # must be a pure numeric sequence ID. Anything else indicates a
        # corrupted/tampered value that could be an IMAP command injection.
        if not remote_message_id.isdigit():
            raise ValueError("Invalid remote_message_id: must be a numeric sequence ID")
        with _imap_client(mailbox.imap_host, mailbox.imap_port, mailbox.imap_tls) as imap:
            _imap_login(imap, mailbox.username, password)
            imap.select("INBOX")
            imap.store(remote_message_id, "+FLAGS", "\\Deleted")
            imap.expunge()


def _smtp_client(host: str, port: int, use_tls: bool, timeout: float = 30):
    """Create an SMTP client, automatically choosing SSL or STARTTLS by port."""
    # Port 465 is the implicit TLS port; always use SSL regardless of the toggle.
    if port == 465:
        return smtplib.SMTP_SSL(host, port, timeout=timeout)
    smtp = smtplib.SMTP(host, port, timeout=timeout)
    # Port 587 is the submission port and requires STARTTLS.
    if use_tls or port == 587:
        smtp.starttls()
        smtp.ehlo()
    return smtp


def _split_header(value: str | None) -> list[str]:
    if not value:
        return []
    return [addr for _name, addr in getaddresses([value]) if addr]


def _contains_non_ascii(*values: str) -> bool:
    try:
        for value in values:
            value.encode("ascii")
    except UnicodeEncodeError:
        return True
    return False


def _imap_login(imap, username: str, password: str) -> None:
    if not _contains_non_ascii(username, password):
        imap.login(username, password)
        return

    def auth_plain(_challenge: bytes) -> bytes:
        return f"\0{username}\0{password}".encode("utf-8")

    imap.authenticate("PLAIN", auth_plain)


def _smtp_login(smtp, username: str, password: str) -> None:
    if not _contains_non_ascii(username, password):
        smtp.login(username, password)
        return

    smtp.ehlo_or_helo_if_needed()
    payload = f"\0{username}\0{password}".encode("utf-8")
    response = b64encode(payload).decode("ascii")
    code, server_response = smtp.docmd("AUTH", f"PLAIN {response}")
    # 235 = successful authentication. We previously also tolerated 503
    # ("bad command sequence" / "already authenticated"), but that masks
    # genuine auth failures on a fresh AUTH attempt, so treat only 235 as
    # success.
    if code != 235:
        raise smtplib.SMTPAuthenticationError(code, server_response)
