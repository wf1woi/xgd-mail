from tests.helpers import build_test_app


def test_frontend_page_is_served(tmp_path):
    client = build_test_app(tmp_path)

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
