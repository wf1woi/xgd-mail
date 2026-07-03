from base64 import b64decode

from mail.mail_transport import _imap_login, _smtp_login


class FakeImapClient:
    def __init__(self) -> None:
        self.login_calls = []
        self.authenticate_calls = []

    def login(self, username, password):
        self.login_calls.append((username, password))

    def authenticate(self, mechanism, authobject):
        self.authenticate_calls.append((mechanism, authobject(b"")))


class FakeSmtpClient:
    def __init__(self) -> None:
        self.login_calls = []
        self.docmd_calls = []
        self.ehlo_calls = 0

    def login(self, username, password):
        self.login_calls.append((username, password))

    def ehlo_or_helo_if_needed(self):
        self.ehlo_calls += 1

    def docmd(self, command, args):
        self.docmd_calls.append((command, args))
        return 235, b"2.7.0 Authentication successful"


def test_imap_login_uses_standard_login_for_ascii_credentials():
    imap = FakeImapClient()

    _imap_login(imap, "alice@example.com", "app-password")

    assert imap.login_calls == [("alice@example.com", "app-password")]
    assert imap.authenticate_calls == []


def test_imap_login_uses_utf8_plain_auth_for_non_ascii_credentials():
    imap = FakeImapClient()

    _imap_login(imap, "测试用户", "中文密码")

    assert imap.login_calls == []
    assert imap.authenticate_calls == [("PLAIN", "\0测试用户\0中文密码".encode("utf-8"))]


def test_smtp_login_uses_standard_login_for_ascii_credentials():
    smtp = FakeSmtpClient()

    _smtp_login(smtp, "alice@example.com", "app-password")

    assert smtp.login_calls == [("alice@example.com", "app-password")]
    assert smtp.docmd_calls == []


def test_smtp_login_uses_utf8_plain_auth_for_non_ascii_credentials():
    smtp = FakeSmtpClient()

    _smtp_login(smtp, "测试用户", "中文密码")

    assert smtp.login_calls == []
    assert smtp.ehlo_calls == 1
    assert len(smtp.docmd_calls) == 1
    command, args = smtp.docmd_calls[0]
    mechanism, encoded_payload = args.split(" ", 1)
    assert command == "AUTH"
    assert mechanism == "PLAIN"
    assert b64decode(encoded_payload) == "\0测试用户\0中文密码".encode("utf-8")
