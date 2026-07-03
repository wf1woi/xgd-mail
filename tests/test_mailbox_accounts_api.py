import smtplib
from fastapi.testclient import TestClient

from tests.helpers import register_and_login
from mail.app import create_app


class FakeSmtpSender:
    def send(self, message):
        pass


def test_user_can_create_and_list_mailbox_accounts_without_exposing_credentials(tmp_path):
    app = create_app(
        {
            "database_url": f"sqlite:///{tmp_path / 'test.db'}",
            "app_secret_key": "test-secret-key-with-at-least-32-bytes",
            "attachment_storage_dir": str(tmp_path / "attachments"),
            "smtp_sender": FakeSmtpSender(),
        }
    )
    client = TestClient(app)
    token = register_and_login(client)

    create_response = client.post(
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

    assert create_response.status_code == 201
    created = create_response.json()
    assert created["display_name"] == "Alice Work"
    assert created["email"] == "alice@work.example"
    assert "password" not in created
    assert "encrypted_password" not in created

    list_response = client.get("/mailboxes", headers={"Authorization": f"Bearer {token}"})

    assert list_response.status_code == 200
    assert list_response.json() == [created]


def test_duplicate_mailbox_account_returns_clear_conflict(tmp_path):
    app = create_app(
        {
            "database_url": f"sqlite:///{tmp_path / 'test.db'}",
            "app_secret_key": "test-secret-key-with-at-least-32-bytes",
            "attachment_storage_dir": str(tmp_path / "attachments"),
        }
    )
    client = TestClient(app)
    token = register_and_login(client)
    payload = {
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
    }

    first_response = client.post("/mailboxes", headers={"Authorization": f"Bearer {token}"}, json=payload)
    second_response = client.post("/mailboxes", headers={"Authorization": f"Bearer {token}"}, json=payload)

    assert first_response.status_code == 201
    assert second_response.status_code == 409
    assert second_response.json()["detail"] == "Mailbox account already exists for this user"


def test_non_ascii_mailbox_credentials_can_be_saved_at_creation(tmp_path):
    app = create_app(
        {
            "database_url": f"sqlite:///{tmp_path / 'test.db'}",
            "app_secret_key": "test-secret-key-with-at-least-32-bytes",
            "attachment_storage_dir": str(tmp_path / "attachments"),
        }
    )
    client = TestClient(app)
    token = register_and_login(client)

    response = client.post(
        "/mailboxes",
        headers={"Authorization": f"Bearer {token}"},
        json={
            "display_name": "Alice Work",
            "email": "alice@work.example",
            "username": "测试用户",
            "password": "应用专用密码",
            "smtp_host": "smtp.work.example",
            "smtp_port": 587,
            "smtp_tls": True,
            "imap_host": "imap.work.example",
            "imap_port": 993,
            "imap_tls": True,
        },
    )

    assert response.status_code == 201
    assert response.json()["username"] == "测试用户"


def test_non_ascii_mailbox_credentials_can_be_saved_at_update(tmp_path):
    app = create_app(
        {
            "database_url": f"sqlite:///{tmp_path / 'test.db'}",
            "app_secret_key": "test-secret-key-with-at-least-32-bytes",
            "attachment_storage_dir": str(tmp_path / "attachments"),
        }
    )
    client = TestClient(app)
    token = register_and_login(client)
    mailbox = client.post(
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
    ).json()

    response = client.patch(
        f"/mailboxes/{mailbox['id']}",
        headers={"Authorization": f"Bearer {token}"},
        json={"password": "中文密码"},
    )

    assert response.status_code == 200


def test_user_can_update_and_delete_mailbox_account(tmp_path):
    app = create_app(
        {
            "database_url": f"sqlite:///{tmp_path / 'test.db'}",
            "app_secret_key": "test-secret-key-with-at-least-32-bytes",
            "attachment_storage_dir": str(tmp_path / "attachments"),
            "smtp_sender": FakeSmtpSender(),
        }
    )
    client = TestClient(app)
    token = register_and_login(client)
    mailbox = client.post(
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
    ).json()

    update_response = client.patch(
        f"/mailboxes/{mailbox['id']}",
        headers={"Authorization": f"Bearer {token}"},
        json={"display_name": "Alice Updated", "smtp_port": 465, "smtp_tls": False},
    )
    delete_response = client.delete(
        f"/mailboxes/{mailbox['id']}",
        headers={"Authorization": f"Bearer {token}"},
    )
    list_response = client.get("/mailboxes", headers={"Authorization": f"Bearer {token}"})

    assert update_response.status_code == 200
    assert update_response.json()["display_name"] == "Alice Updated"
    assert update_response.json()["smtp_port"] == 465
    assert update_response.json()["smtp_tls"] is False
    assert delete_response.status_code == 204
    assert list_response.json() == []


def test_deleting_mailbox_account_removes_its_messages_from_local_view(tmp_path):
    app = create_app(
        {
            "database_url": f"sqlite:///{tmp_path / 'test.db'}",
            "app_secret_key": "test-secret-key-with-at-least-32-bytes",
            "attachment_storage_dir": str(tmp_path / "attachments"),
            "smtp_sender": FakeSmtpSender(),
        }
    )
    client = TestClient(app)
    token = register_and_login(client)
    mailbox = client.post(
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
    ).json()
    send_response = client.post(
        "/messages/send",
        headers={"Authorization": f"Bearer {token}"},
        json={
            "mailbox_id": mailbox["id"],
            "to": ["bob@example.com"],
            "subject": "Message owned by mailbox",
            "text_body": "This should disappear with the mailbox.",
        },
    )
    before_delete_response = client.get("/messages", headers={"Authorization": f"Bearer {token}"})

    delete_response = client.delete(
        f"/mailboxes/{mailbox['id']}",
        headers={"Authorization": f"Bearer {token}"},
    )
    messages_response = client.get("/messages", headers={"Authorization": f"Bearer {token}"})

    assert send_response.status_code == 201
    assert len(before_delete_response.json()) == 1
    assert delete_response.status_code == 204
    assert messages_response.json() == []


class FakeSmtpSender:
    def __init__(self) -> None:
        self.tested = []

    def send(self, message):
        pass

    def test_connection(self, host, port, use_tls, username, password, timeout=8):
        self.tested.append((host, port, use_tls, username, password))


class FakeImapSynchronizer:
    def __init__(self) -> None:
        self.tested = []

    def test_connection(self, mailbox, password):
        self.tested.append((mailbox, password))

    def fetch_latest(self, mailbox, password, limit):
        return []

    def delete_remote(self, mailbox, password, remote_message_id):
        pass


class AuthenticationFailingImapSynchronizer:
    def test_connection(self, mailbox, password):
        raise OSError("authentication failed: user or password not match")


class AuthenticationFailingSmtpSender:
    def send(self, message):
        pass

    def test_connection(self, host, port, use_tls, username, password, timeout=8):
        raise smtplib.SMTPAuthenticationError(535, b"authentication failed")


def test_user_can_test_mailbox_credentials_before_saving(tmp_path):
    imap_synchronizer = FakeImapSynchronizer()
    smtp_sender = FakeSmtpSender()
    app = create_app(
        {
            "database_url": f"sqlite:///{tmp_path / 'test.db'}",
            "app_secret_key": "test-secret-key-with-at-least-32-bytes",
            "attachment_storage_dir": str(tmp_path / "attachments"),
            "imap_synchronizer": imap_synchronizer,
            "smtp_sender": smtp_sender,
        }
    )
    client = TestClient(app)
    token = register_and_login(client)

    response = client.post(
        "/mailboxes/test",
        headers={"Authorization": f"Bearer {token}"},
        json={
            "display_name": "Test",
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

    assert response.status_code == 200
    assert response.json() == {
        "ok": True,
        "imap_ok": True,
        "smtp_ok": True,
        "imap_error": None,
        "smtp_error": None,
    }
    assert len(imap_synchronizer.tested) == 1
    assert imap_synchronizer.tested[0][0].imap_host == "imap.work.example"
    assert imap_synchronizer.tested[0][1] == "mailbox-app-password"
    assert len(smtp_sender.tested) == 1
    assert smtp_sender.tested[0][0] == "smtp.work.example"


def test_mailbox_test_returns_clear_authentication_error(tmp_path):
    app = create_app(
        {
            "database_url": f"sqlite:///{tmp_path / 'test.db'}",
            "app_secret_key": "test-secret-key-with-at-least-32-bytes",
            "attachment_storage_dir": str(tmp_path / "attachments"),
            "imap_synchronizer": AuthenticationFailingImapSynchronizer(),
            "smtp_sender": FakeSmtpSender(),
        }
    )
    client = TestClient(app)
    token = register_and_login(client)

    response = client.post(
        "/mailboxes/test",
        headers={"Authorization": f"Bearer {token}"},
        json={
            "display_name": "Test",
            "email": "alice@work.example",
            "username": "alice@work.example",
            "password": "wrong-password",
            "smtp_host": "smtp.work.example",
            "smtp_port": 587,
            "smtp_tls": True,
            "imap_host": "imap.work.example",
            "imap_port": 993,
            "imap_tls": True,
        },
    )

    assert response.status_code == 200
    data = response.json()
    assert data["ok"] is False
    assert data["imap_ok"] is False
    assert data["smtp_ok"] is True
    assert data["imap_error"] == (
        "IMAP authentication failed. The mailbox provider rejected the mailbox username or "
        "app password. Check that IMAP access is enabled and use the provider's app password "
        "or authorization code."
    )
