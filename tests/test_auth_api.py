from fastapi.testclient import TestClient

from mail.app import create_app


def test_user_can_register_login_and_read_current_user(tmp_path):
    app = create_app(
        {
            "database_url": f"sqlite:///{tmp_path / 'test.db'}",
            "app_secret_key": "test-secret-key-with-at-least-32-bytes",
            "attachment_storage_dir": str(tmp_path / "attachments"),
        }
    )
    client = TestClient(app)

    register_response = client.post(
        "/auth/register",
        json={"email": "alice@example.com", "password": "correct horse battery staple"},
    )

    assert register_response.status_code == 201
    assert register_response.json()["email"] == "alice@example.com"

    token_response = client.post(
        "/auth/token",
        data={"username": "alice@example.com", "password": "correct horse battery staple"},
    )

    assert token_response.status_code == 200
    token_payload = token_response.json()
    assert token_payload["token_type"] == "bearer"
    assert token_payload["access_token"]
    assert token_payload["refresh_token"]
    assert "mail:read" in token_payload["scope"]

    me_response = client.get(
        "/auth/me",
        headers={"Authorization": f"Bearer {token_payload['access_token']}"},
    )

    assert me_response.status_code == 200
    assert me_response.json()["email"] == "alice@example.com"


def test_user_can_refresh_access_token(tmp_path):
    app = create_app(
        {
            "database_url": f"sqlite:///{tmp_path / 'test.db'}",
            "app_secret_key": "test-secret-key-with-at-least-32-bytes",
            "attachment_storage_dir": str(tmp_path / "attachments"),
        }
    )
    client = TestClient(app)
    client.post(
        "/auth/register",
        json={"email": "alice@example.com", "password": "correct horse battery staple"},
    )
    token_response = client.post(
        "/auth/token",
        data={"username": "alice@example.com", "password": "correct horse battery staple"},
    )

    refresh_response = client.post(
        "/auth/refresh",
        json={"refresh_token": token_response.json()["refresh_token"]},
    )

    assert refresh_response.status_code == 200
    refreshed = refresh_response.json()
    assert refreshed["token_type"] == "bearer"
    assert refreshed["access_token"]
    assert refreshed["refresh_token"]


def test_refresh_token_cannot_be_reused_after_rotation(tmp_path):
    app = create_app(
        {
            "database_url": f"sqlite:///{tmp_path / 'test.db'}",
            "app_secret_key": "test-secret-key-with-at-least-32-bytes",
            "attachment_storage_dir": str(tmp_path / "attachments"),
        }
    )
    client = TestClient(app)
    client.post(
        "/auth/register",
        json={"email": "alice@example.com", "password": "correct horse battery staple"},
    )
    token_response = client.post(
        "/auth/token",
        data={"username": "alice@example.com", "password": "correct horse battery staple"},
    )
    refresh_token = token_response.json()["refresh_token"]

    first_refresh = client.post("/auth/refresh", json={"refresh_token": refresh_token})
    second_refresh = client.post("/auth/refresh", json={"refresh_token": refresh_token})

    assert first_refresh.status_code == 200
    assert second_refresh.status_code == 401
    assert second_refresh.json()["detail"] == "Invalid refresh token"


def test_token_scope_limits_protected_actions(tmp_path):
    app = create_app(
        {
            "database_url": f"sqlite:///{tmp_path / 'test.db'}",
            "app_secret_key": "test-secret-key-with-at-least-32-bytes",
            "attachment_storage_dir": str(tmp_path / "attachments"),
        }
    )
    client = TestClient(app)
    client.post(
        "/auth/register",
        json={"email": "alice@example.com", "password": "correct horse battery staple"},
    )
    token_response = client.post(
        "/auth/token",
        data={
            "username": "alice@example.com",
            "password": "correct horse battery staple",
            "scope": "mail:read",
        },
    )

    response = client.post(
        "/mailboxes",
        headers={"Authorization": f"Bearer {token_response.json()['access_token']}"},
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

    assert response.status_code == 403
    assert response.json()["detail"] == "Missing required scope: mail:accounts"
