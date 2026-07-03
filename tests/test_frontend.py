from fastapi.testclient import TestClient

from mail.app import create_app


def test_frontend_page_is_served(tmp_path):
    app = create_app(
        {
            "database_url": f"sqlite:///{tmp_path / 'test.db'}",
            "app_secret_key": "test-secret-key-with-at-least-32-bytes",
            "attachment_storage_dir": str(tmp_path / "attachments"),
        }
    )
    client = TestClient(app)

    response = client.get("/")

    assert response.status_code == 200
    assert "xgd-mail" in response.text
    assert "登录" in response.text
    assert "注册" in response.text
    assert "收件箱" in response.text
    assert "已发送" in response.text
    assert "添加邮箱" in response.text
    assert "应用专用密码" in response.text
    assert "写信" in response.text
    assert 'id="authPage"' in response.text
    assert 'id="app"' in response.text
    assert 'id="toastStack"' in response.text
    assert 'id="messageList"' in response.text
    assert 'id="composeMailbox"' in response.text
    assert "smtp_host" in response.text
    assert "imap_host" in response.text
