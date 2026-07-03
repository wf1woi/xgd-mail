from fastapi.testclient import TestClient

from tests.helpers import register_and_login
from mail.app import create_app
from mail.database import get_session
from mail.mail_transport import InboundEmail
from mail.models import Message


class FakeSmtpSender:
    def __init__(self) -> None:
        self.sent_messages = []

    def send(self, message):
        self.sent_messages.append(message)


class FakeImapSynchronizer:
    def __init__(self) -> None:
        self.deleted_remote_ids = []

    def fetch_latest(self, mailbox, password, limit):
        return [
            InboundEmail(
                remote_message_id="imap-uid-1",
                sender="bob@example.com",
                to=["alice@work.example"],
                cc=[],
                bcc=[],
                reply_to=None,
                subject="Welcome",
                text_body="Welcome to the project.",
                html_body=None,
            )
        ]

    def delete_remote(self, mailbox, password, remote_message_id):
        self.deleted_remote_ids.append(remote_message_id)


class ForceSyncImapSynchronizer:
    def __init__(self) -> None:
        self.fetch_count = 0

    def fetch_latest(self, mailbox, password, limit):
        self.fetch_count += 1
        subject = "Welcome Updated" if self.fetch_count > 1 else "Welcome"
        return [
            InboundEmail(
                remote_message_id="imap-uid-1",
                sender="bob@example.com",
                to=["alice@work.example"],
                cc=[],
                bcc=[],
                reply_to=None,
                subject=subject,
                text_body="Welcome to the project.",
                html_body=None,
            )
        ]

    def delete_remote(self, mailbox, password, remote_message_id):
        pass


class FailingImapSynchronizer:
    def fetch_latest(self, mailbox, password, limit):
        raise OSError("DNS lookup failed for imap.work.example")


class AuthenticationFailingImapSynchronizer:
    def fetch_latest(self, mailbox, password, limit):
        raise OSError(
            "command: LOGOUT => unexpected tagged response: "
            "b'LKCJ1 NO authentication failed: user or password not match'"
        )


def create_mailbox(client: TestClient, token: str) -> dict:
    response = client.post(
        "/mailboxes",
        headers={"Authorization": f"Bearer {token}"},
        json={
            "display_name": "Alice Work",
            "email": "alice@work.example",
            "username": "alice@work.example",
            "password": "mailbox-app-password",
            "smtp_host": "smtp.work.example",
            "smtp_port": 587,
            "smtp_tls": True,
            "imap_host": "imap.work.example",
            "imap_port": 993,
            "imap_tls": True,
        },
    )
    return response.json()


def test_user_can_send_message_and_read_it_from_local_message_list(tmp_path):
    smtp_sender = FakeSmtpSender()
    app = create_app(
        {
            "database_url": f"sqlite:///{tmp_path / 'test.db'}",
            "app_secret_key": "test-secret-key-with-at-least-32-bytes",
            "attachment_storage_dir": str(tmp_path / "attachments"),
            "smtp_sender": smtp_sender,
        }
    )
    client = TestClient(app)
    token = register_and_login(client)
    mailbox = create_mailbox(client, token)

    send_response = client.post(
        "/messages/send",
        headers={"Authorization": f"Bearer {token}"},
        json={
            "mailbox_id": mailbox["id"],
            "to": ["bob@example.com"],
            "cc": ["carol@example.com"],
            "bcc": ["dave@example.com"],
            "reply_to": "replies@example.com",
            "subject": "Quarterly update",
            "text_body": "Hello from the mail service.",
            "html_body": "<p>Hello from the mail service.</p>",
        },
    )

    assert send_response.status_code == 201
    sent_message = send_response.json()
    assert sent_message["subject"] == "Quarterly update"
    assert sent_message["direction"] == "sent"
    assert sent_message["folder"] == "sent"
    assert sent_message["to"] == ["bob@example.com"]
    assert len(smtp_sender.sent_messages) == 1

    list_response = client.get("/messages", headers={"Authorization": f"Bearer {token}"})

    assert list_response.status_code == 200
    assert list_response.json() == [sent_message]


def test_user_can_filter_messages_by_mailbox_account(tmp_path):
    smtp_sender = FakeSmtpSender()
    app = create_app(
        {
            "database_url": f"sqlite:///{tmp_path / 'test.db'}",
            "app_secret_key": "test-secret-key-with-at-least-32-bytes",
            "attachment_storage_dir": str(tmp_path / "attachments"),
            "smtp_sender": smtp_sender,
        }
    )
    client = TestClient(app)
    token = register_and_login(client)
    first_mailbox = create_mailbox(client, token)
    second_mailbox = client.post(
        "/mailboxes",
        headers={"Authorization": f"Bearer {token}"},
        json={
            "display_name": "Alice Personal",
            "email": "alice@personal.example",
            "username": "alice@personal.example",
            "password": "mailbox-app-password",
            "smtp_host": "smtp.personal.example",
            "smtp_port": 587,
            "smtp_tls": True,
            "imap_host": "imap.personal.example",
            "imap_port": 993,
            "imap_tls": True,
        },
    ).json()
    first_message = client.post(
        "/messages/send",
        headers={"Authorization": f"Bearer {token}"},
        json={
            "mailbox_id": first_mailbox["id"],
            "to": ["bob@example.com"],
            "subject": "Work update",
            "text_body": "Work message.",
        },
    ).json()
    client.post(
        "/messages/send",
        headers={"Authorization": f"Bearer {token}"},
        json={
            "mailbox_id": second_mailbox["id"],
            "to": ["bob@example.com"],
            "subject": "Personal update",
            "text_body": "Personal message.",
        },
    )

    list_response = client.get(
        f"/messages?mailbox_id={first_mailbox['id']}",
        headers={"Authorization": f"Bearer {token}"},
    )

    assert list_response.status_code == 200
    assert list_response.json() == [first_message]


def test_user_can_synchronise_incoming_messages_without_duplicates(tmp_path):
    app = create_app(
        {
            "database_url": f"sqlite:///{tmp_path / 'test.db'}",
            "app_secret_key": "test-secret-key-with-at-least-32-bytes",
            "attachment_storage_dir": str(tmp_path / "attachments"),
            "imap_synchronizer": FakeImapSynchronizer(),
        }
    )
    client = TestClient(app)
    token = register_and_login(client)
    mailbox = create_mailbox(client, token)

    first_sync = client.post(
        f"/mailboxes/{mailbox['id']}/sync",
        headers={"Authorization": f"Bearer {token}"},
    )
    second_sync = client.post(
        f"/mailboxes/{mailbox['id']}/sync",
        headers={"Authorization": f"Bearer {token}"},
    )

    assert first_sync.status_code == 200
    assert first_sync.json() == {"imported_count": 1}
    assert second_sync.status_code == 200
    assert second_sync.json() == {"imported_count": 0}

    list_response = client.get("/messages", headers={"Authorization": f"Bearer {token}"})

    assert list_response.status_code == 200
    messages = list_response.json()
    assert len(messages) == 1
    assert messages[0]["direction"] == "incoming"
    assert messages[0]["folder"] == "inbox"
    assert messages[0]["subject"] == "Welcome"


def test_force_sync_updates_existing_messages(tmp_path):
    imap_synchronizer = ForceSyncImapSynchronizer()
    app = create_app(
        {
            "database_url": f"sqlite:///{tmp_path / 'test.db'}",
            "app_secret_key": "test-secret-key-with-at-least-32-bytes",
            "attachment_storage_dir": str(tmp_path / "attachments"),
            "imap_synchronizer": imap_synchronizer,
        }
    )
    client = TestClient(app)
    token = register_and_login(client)
    mailbox = create_mailbox(client, token)

    first_sync = client.post(
        f"/mailboxes/{mailbox['id']}/sync",
        headers={"Authorization": f"Bearer {token}"},
    )
    force_sync = client.post(
        f"/mailboxes/{mailbox['id']}/sync?force=true",
        headers={"Authorization": f"Bearer {token}"},
    )
    list_response = client.get("/messages", headers={"Authorization": f"Bearer {token}"})

    assert first_sync.status_code == 200
    assert first_sync.json() == {"imported_count": 1}
    assert force_sync.status_code == 200
    assert force_sync.json() == {"imported_count": 1}
    assert len(list_response.json()) == 1
    assert list_response.json()[0]["subject"] == "Welcome Updated"


def test_force_sync_with_recover_deleted_restores_deleted_messages(tmp_path):
    imap_synchronizer = ForceSyncImapSynchronizer()
    app = create_app(
        {
            "database_url": f"sqlite:///{tmp_path / 'test.db'}",
            "app_secret_key": "test-secret-key-with-at-least-32-bytes",
            "attachment_storage_dir": str(tmp_path / "attachments"),
            "imap_synchronizer": imap_synchronizer,
        }
    )
    client = TestClient(app)
    token = register_and_login(client)
    mailbox = create_mailbox(client, token)

    client.post(f"/mailboxes/{mailbox['id']}/sync", headers={"Authorization": f"Bearer {token}"})
    message = client.get("/messages", headers={"Authorization": f"Bearer {token}"}).json()[0]
    client.delete(f"/messages/{message['id']}", headers={"Authorization": f"Bearer {token}"})

    force_sync = client.post(
        f"/mailboxes/{mailbox['id']}/sync?force=true",
        headers={"Authorization": f"Bearer {token}"},
    )
    recover_sync = client.post(
        f"/mailboxes/{mailbox['id']}/sync?force=true&recover_deleted=true",
        headers={"Authorization": f"Bearer {token}"},
    )
    list_response = client.get("/messages", headers={"Authorization": f"Bearer {token}"})

    assert force_sync.status_code == 200
    assert force_sync.json() == {"imported_count": 0}
    assert recover_sync.status_code == 200
    assert recover_sync.json() == {"imported_count": 1}
    assert len(list_response.json()) == 1
    assert list_response.json()[0]["is_deleted"] is False


def test_imap_synchronisation_failure_explains_connection_problem(tmp_path):
    app = create_app(
        {
            "database_url": f"sqlite:///{tmp_path / 'test.db'}",
            "app_secret_key": "test-secret-key-with-at-least-32-bytes",
            "attachment_storage_dir": str(tmp_path / "attachments"),
            "imap_synchronizer": FailingImapSynchronizer(),
        }
    )
    client = TestClient(app)
    token = register_and_login(client)
    mailbox = create_mailbox(client, token)

    response = client.post(
        f"/mailboxes/{mailbox['id']}/sync",
        headers={"Authorization": f"Bearer {token}"},
    )

    assert response.status_code == 502
    assert response.json()["detail"] == (
        "IMAP synchronisation failed. Check the mailbox IMAP host, port, TLS setting, "
        "username, and app password. Cause: DNS lookup failed for imap.work.example"
    )


def test_imap_authentication_failure_returns_clear_mailbox_credential_error(tmp_path):
    app = create_app(
        {
            "database_url": f"sqlite:///{tmp_path / 'test.db'}",
            "app_secret_key": "test-secret-key-with-at-least-32-bytes",
            "attachment_storage_dir": str(tmp_path / "attachments"),
            "imap_synchronizer": AuthenticationFailingImapSynchronizer(),
        }
    )
    client = TestClient(app)
    token = register_and_login(client)
    mailbox = create_mailbox(client, token)

    response = client.post(
        f"/mailboxes/{mailbox['id']}/sync",
        headers={"Authorization": f"Bearer {token}"},
    )

    assert response.status_code == 400
    assert response.json()["detail"] == (
        "IMAP authentication failed. The mailbox provider rejected the mailbox username or "
        "app password. Check that IMAP access is enabled and use the provider's app password "
        "or authorization code."
    )


def test_user_can_locally_delete_message_without_remote_deletion(tmp_path):
    app = create_app(
        {
            "database_url": f"sqlite:///{tmp_path / 'test.db'}",
            "app_secret_key": "test-secret-key-with-at-least-32-bytes",
            "attachment_storage_dir": str(tmp_path / "attachments"),
            "imap_synchronizer": FakeImapSynchronizer(),
        }
    )
    client = TestClient(app)
    token = register_and_login(client)
    mailbox = create_mailbox(client, token)
    client.post(f"/mailboxes/{mailbox['id']}/sync", headers={"Authorization": f"Bearer {token}"})
    message = client.get("/messages", headers={"Authorization": f"Bearer {token}"}).json()[0]

    detail_response = client.get(
        f"/messages/{message['id']}",
        headers={"Authorization": f"Bearer {token}"},
    )
    delete_response = client.delete(
        f"/messages/{message['id']}",
        headers={"Authorization": f"Bearer {token}"},
    )
    list_response = client.get("/messages", headers={"Authorization": f"Bearer {token}"})

    assert detail_response.status_code == 200
    assert detail_response.json()["subject"] == "Welcome"
    assert delete_response.status_code == 204
    assert list_response.json() == []


def test_user_can_request_remote_deletion_explicitly(tmp_path):
    imap_synchronizer = FakeImapSynchronizer()
    app = create_app(
        {
            "database_url": f"sqlite:///{tmp_path / 'test.db'}",
            "app_secret_key": "test-secret-key-with-at-least-32-bytes",
            "attachment_storage_dir": str(tmp_path / "attachments"),
            "imap_synchronizer": imap_synchronizer,
        }
    )
    client = TestClient(app)
    token = register_and_login(client)
    mailbox = create_mailbox(client, token)
    client.post(f"/mailboxes/{mailbox['id']}/sync", headers={"Authorization": f"Bearer {token}"})
    message = client.get("/messages", headers={"Authorization": f"Bearer {token}"}).json()[0]

    delete_response = client.delete(
        f"/messages/{message['id']}?remote=true",
        headers={"Authorization": f"Bearer {token}"},
    )

    assert delete_response.status_code == 204
    assert imap_synchronizer.deleted_remote_ids == ["imap-uid-1"]


def test_user_can_upload_and_download_message_attachment(tmp_path):
    smtp_sender = FakeSmtpSender()
    app = create_app(
        {
            "database_url": f"sqlite:///{tmp_path / 'test.db'}",
            "app_secret_key": "test-secret-key-with-at-least-32-bytes",
            "attachment_storage_dir": str(tmp_path / "attachments"),
            "smtp_sender": smtp_sender,
        }
    )
    client = TestClient(app)
    token = register_and_login(client)
    mailbox = create_mailbox(client, token)
    message = client.post(
        "/messages/send",
        headers={"Authorization": f"Bearer {token}"},
        json={
            "mailbox_id": mailbox["id"],
            "to": ["bob@example.com"],
            "subject": "With attachment",
            "text_body": "See attached.",
        },
    ).json()

    upload_response = client.post(
        f"/messages/{message['id']}/attachments",
        headers={"Authorization": f"Bearer {token}"},
        files={"file": ("note.txt", b"attachment contents", "text/plain")},
    )

    assert upload_response.status_code == 201
    attachment = upload_response.json()
    assert attachment["filename"] == "note.txt"
    assert attachment["content_type"] == "text/plain"
    assert attachment["size"] == len(b"attachment contents")

    download_response = client.get(
        f"/attachments/{attachment['id']}",
        headers={"Authorization": f"Bearer {token}"},
    )

    assert download_response.status_code == 200
    assert download_response.content == b"attachment contents"
    assert download_response.headers["content-type"].startswith("text/plain")


def test_user_can_see_attachment_metadata_when_reading_message(tmp_path):
    smtp_sender = FakeSmtpSender()
    app = create_app(
        {
            "database_url": f"sqlite:///{tmp_path / 'test.db'}",
            "app_secret_key": "test-secret-key-with-at-least-32-bytes",
            "attachment_storage_dir": str(tmp_path / "attachments"),
            "smtp_sender": smtp_sender,
        }
    )
    client = TestClient(app)
    token = register_and_login(client)
    mailbox = create_mailbox(client, token)
    message = client.post(
        "/messages/send",
        headers={"Authorization": f"Bearer {token}"},
        json={
            "mailbox_id": mailbox["id"],
            "to": ["bob@example.com"],
            "subject": "With attachment metadata",
            "text_body": "See attached.",
        },
    ).json()
    attachment = client.post(
        f"/messages/{message['id']}/attachments",
        headers={"Authorization": f"Bearer {token}"},
        files={"file": ("note.txt", b"attachment contents", "text/plain")},
    ).json()

    detail_response = client.get(
        f"/messages/{message['id']}",
        headers={"Authorization": f"Bearer {token}"},
    )

    assert detail_response.status_code == 200
    assert detail_response.json()["attachments"] == [attachment]


def test_message_list_normalizes_recipients_with_display_names(tmp_path):
    smtp_sender = FakeSmtpSender()
    app = create_app(
        {
            "database_url": f"sqlite:///{tmp_path / 'test.db'}",
            "app_secret_key": "test-secret-key-with-at-least-32-bytes",
            "attachment_storage_dir": str(tmp_path / "attachments"),
            "smtp_sender": smtp_sender,
        }
    )
    client = TestClient(app)
    token = register_and_login(client)
    mailbox = create_mailbox(client, token)
    message = client.post(
        "/messages/send",
        headers={"Authorization": f"Bearer {token}"},
        json={
            "mailbox_id": mailbox["id"],
            "to": ["bob@example.com"],
            "subject": "With display names",
            "text_body": "Body.",
        },
    ).json()

    with next(get_session(app.state.session_factory)) as session:
        db_message = session.get(Message, message["id"])
        db_message.to_recipients = ["跨境事业群 <kjsyq@xgd.com>", "Alice <alice@example.com>"]
        session.commit()

    list_response = client.get("/messages", headers={"Authorization": f"Bearer {token}"})

    assert list_response.status_code == 200
    messages = list_response.json()
    assert len(messages) == 1
    assert messages[0]["to"] == ["kjsyq@xgd.com", "alice@example.com"]


class InlineImageImapSynchronizer:
    def __init__(self) -> None:
        self.deleted_remote_ids = []

    def fetch_latest(self, mailbox, password, limit):
        from email.message import EmailMessage
        from mail.mail_transport import ImapSynchronizer

        msg = EmailMessage()
        msg["Subject"] = "Welcome with image"
        msg["From"] = "bob@example.com"
        msg["To"] = "alice@work.example"
        msg.make_related()
        msg.add_alternative('<p>Hello <img src="cid:image1"></p>', subtype="html")
        image = EmailMessage()
        image.set_content(b"fake-image-bytes", maintype="image", subtype="png")
        image["Content-ID"] = "<image1>"
        image["Content-Disposition"] = "inline"
        msg.attach(image)
        raw = msg.as_bytes()
        return [ImapSynchronizer()._parse_message(raw, b"imap-uid-inline")]

    def delete_remote(self, mailbox, password, remote_message_id):
        self.deleted_remote_ids.append(remote_message_id)


def test_sync_replaces_inline_image_cids_with_data_uris(tmp_path):
    imap_synchronizer = InlineImageImapSynchronizer()
    app = create_app(
        {
            "database_url": f"sqlite:///{tmp_path / 'test.db'}",
            "app_secret_key": "test-secret-key-with-at-least-32-bytes",
            "attachment_storage_dir": str(tmp_path / "attachments"),
            "imap_synchronizer": imap_synchronizer,
        }
    )
    client = TestClient(app)
    token = register_and_login(client)
    mailbox = create_mailbox(client, token)

    sync_response = client.post(
        f"/mailboxes/{mailbox['id']}/sync",
        headers={"Authorization": f"Bearer {token}"},
    )
    list_response = client.get("/messages", headers={"Authorization": f"Bearer {token}"})

    assert sync_response.status_code == 200
    messages = list_response.json()
    assert len(messages) == 1
    assert 'src="data:image/png;base64,' in messages[0]["html_body"]
    assert "cid:image1" not in messages[0]["html_body"]
    assert len(messages[0]["attachments"]) == 1
    assert messages[0]["attachments"][0]["filename"] == "image1"
    assert messages[0]["attachments"][0]["content_type"] == "image/png"
