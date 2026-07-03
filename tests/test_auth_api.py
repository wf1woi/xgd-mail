from tests.helpers import build_test_app

EMAIL = "alice@example.com"
PASSWORD = "correct horse battery staple"


def _login(client) -> "Response":
    client.post("/auth/register", json={"email": EMAIL, "password": PASSWORD})
    return client.post("/auth/token", data={"username": EMAIL, "password": PASSWORD})


def test_user_can_register_login_and_read_current_user(tmp_path):
    client = build_test_app(tmp_path)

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
    client = build_test_app(tmp_path)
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
    client = build_test_app(tmp_path)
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
    client = build_test_app(tmp_path)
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


def test_login_sets_refresh_token_as_http_only_cookie(tmp_path):
    client = build_test_app(tmp_path)
    login_response = _login(client)

    cookies = client.cookies
    assert "refresh_token" in cookies
    set_cookie = login_response.headers.get("set-cookie", "")
    # The cookie must be httpOnly and SameSite=Strict.
    assert "httponly" in set_cookie.lower()
    assert "samesite=strict" in set_cookie.lower()
    assert "path=/auth" in set_cookie.lower()


def test_refresh_via_cookie_requires_csrf_header(tmp_path):
    client = build_test_app(tmp_path)
    login = _login(client).json()

    # The refresh cookie is present from login (the TestClient stores it), but
    # a cookie-based refresh must send the CSRF header. Without it the request
    # is rejected with 403 even though the cookie is valid.
    refresh_response = client.post("/auth/refresh")
    assert refresh_response.status_code == 403
    assert refresh_response.json()["detail"] == "Missing CSRF protection header"

    # With the CSRF header, the cookie-based refresh succeeds and rotates the cookie.
    old_cookie = client.cookies.get("refresh_token")
    refreshed = client.post("/auth/refresh", headers={"X-CSRF-Protection": "1"})
    assert refreshed.status_code == 200
    assert refreshed.json()["access_token"]
    # The refresh cookie must have been rotated (old value invalidated).
    assert refreshed.headers["set-cookie"]
    assert client.cookies.get("refresh_token") != old_cookie


def test_logout_revokes_refresh_tokens_and_clears_cookie(tmp_path):
    client = build_test_app(tmp_path)
    login = _login(client).json()
    access_token = login["access_token"]

    logout_response = client.post(
        "/auth/logout",
        headers={"Authorization": f"Bearer {access_token}"},
    )
    assert logout_response.status_code == 204
    # The refresh cookie is cleared.
    assert "refresh_token=" in logout_response.headers.get("set-cookie", "").lower()

    # The previously issued refresh token (in the login body) can no longer be used.
    reuse = client.post("/auth/refresh", json={"refresh_token": login["refresh_token"]})
    assert reuse.status_code == 401
