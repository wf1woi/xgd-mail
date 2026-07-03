from pathlib import Path

from fastapi.testclient import TestClient

from mail.app import create_app

# Shared test configuration. Every integration test uses the same secret key,
# a per-test SQLite database under tmp_path, and a per-test attachments dir.
TEST_SECRET_KEY = "test-secret-key-with-at-least-32-bytes"


def build_test_app(tmp_path: Path, **overrides) -> TestClient:
    """Create a FastAPI TestClient wired to an isolated temp database.

    The base config (database_url, app_secret_key, attachment_storage_dir) is
    identical across the integration tests; callers only vary the optional
    dependency overrides (smtp_sender, imap_synchronizer). This avoids the
    ~6-line config dict being duplicated 20+ times.
    """
    config: dict[str, object] = {
        "database_url": f"sqlite:///{tmp_path / 'test.db'}",
        "app_secret_key": TEST_SECRET_KEY,
        "attachment_storage_dir": str(tmp_path / "attachments"),
    }
    config.update(overrides)
    return TestClient(create_app(config))


def register_and_login(client: TestClient, email: str = "alice@example.com") -> str:
    password = "correct horse battery staple"
    client.post("/auth/register", json={"email": email, "password": password})
    token_response = client.post("/auth/token", data={"username": email, "password": password})
    return token_response.json()["access_token"]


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
