# xgd-mail

[English README](./README.md)

基于 FastAPI、SQLite、SQLAlchemy 和 `uv` 构建的独立 API 邮件服务。

这个项目是一个参考实现，后续可以集成到更大的项目服务中。它支持多用户、OAuth 风格 Bearer Token 和 scope、邮箱凭据加密存储、SMTP 发信、IMAP 同步、本地邮件存储、本地删除/远端删除，以及附件上传下载。

## 环境要求

- Python 3.14
- uv

## 安装依赖

```bash
uv sync
```

## 配置

可以创建本地 `.env` 文件，也可以在 shell 中导出同名环境变量：

```bash
APP_SECRET_KEY="replace-with-a-long-random-secret-at-least-32-chars"
DATABASE_URL="sqlite:///./xgd-mail.db"
ATTACHMENT_STORAGE_DIR="storage/attachments"
```

`APP_SECRET_KEY` 用于 JWT 签名和邮箱凭据加密。请妥善保管。它一旦变更，之前已经加密存储的邮箱密码将无法解密。

## 启动服务

```bash
uv run main.py
```

API 地址：

```text
http://127.0.0.1:8000
```

OpenAPI 文档地址：

```text
http://127.0.0.1:8000/docs
```

前端控制台地址：

```text
http://127.0.0.1:8000/
```

## 快速开始

设置 API 地址变量：

```bash
API="http://127.0.0.1:8000"
```

注册用户：

```bash
curl -sS -X POST "$API/auth/register" \
  -H "Content-Type: application/json" \
  -d '{
    "email": "alice@example.com",
    "password": "correct horse battery staple"
  }'
```

登录并保存 token：

```bash
TOKEN_RESPONSE=$(curl -sS -X POST "$API/auth/token" \
  -H "Content-Type: application/x-www-form-urlencoded" \
  -d "username=alice@example.com" \
  -d "password=correct horse battery staple")

ACCESS_TOKEN=$(printf "%s" "$TOKEN_RESPONSE" | uv run python -c 'import json,sys; print(json.load(sys.stdin)["access_token"])')
REFRESH_TOKEN=$(printf "%s" "$TOKEN_RESPONSE" | uv run python -c 'import json,sys; print(json.load(sys.stdin)["refresh_token"])')
```

查看当前用户：

```bash
curl -sS "$API/auth/me" \
  -H "Authorization: Bearer $ACCESS_TOKEN"
```

刷新 access token：

```bash
curl -sS -X POST "$API/auth/refresh" \
  -H "Content-Type: application/json" \
  -d "{\"refresh_token\":\"$REFRESH_TOKEN\"}"
```

refresh token 会轮换。刷新成功后，请使用响应里的新 `refresh_token`。

## 添加邮箱账号

建议使用邮箱服务商提供的应用专用密码或邮箱专用密码。除非服务商明确要求，否则不要使用主账号密码。
如果邮箱登录凭据包含中文等非 ASCII 字符，服务会在邮箱服务商支持时使用 UTF-8 `AUTH PLAIN` 登录。仍然建议优先使用服务商生成的应用专用密码，因为它更适合 SMTP/IMAP API 调用。
下面的 host 是占位示例。发送或同步邮件前，请替换成邮箱服务商提供的真实 SMTP 和 IMAP 地址。

```bash
curl -sS -X POST "$API/mailboxes" \
  -H "Authorization: Bearer $ACCESS_TOKEN" \
  -H "Content-Type: application/json" \
  -d '{
    "display_name": "Alice Work",
    "email": "alice@work.example",
    "username": "alice@work.example",
    "password": "mailbox-app-password",
    "smtp_host": "smtp.work.example",
    "smtp_port": 587,
    "smtp_tls": true,
    "imap_host": "imap.work.example",
    "imap_port": 993,
    "imap_tls": true
  }'
```

查看邮箱账号列表：

```bash
curl -sS "$API/mailboxes" \
  -H "Authorization: Bearer $ACCESS_TOKEN"
```

更新邮箱账号：

```bash
curl -sS -X PATCH "$API/mailboxes/1" \
  -H "Authorization: Bearer $ACCESS_TOKEN" \
  -H "Content-Type: application/json" \
  -d '{
    "display_name": "Alice Updated",
    "smtp_port": 465,
    "smtp_tls": false
  }'
```

删除邮箱账号及其本地邮件：

```bash
curl -sS -X DELETE "$API/mailboxes/1" \
  -H "Authorization: Bearer $ACCESS_TOKEN"
```

## 发送邮件

```bash
curl -sS -X POST "$API/messages/send" \
  -H "Authorization: Bearer $ACCESS_TOKEN" \
  -H "Content-Type: application/json" \
  -d '{
    "mailbox_id": 1,
    "to": ["bob@example.com"],
    "cc": ["carol@example.com"],
    "bcc": [],
    "reply_to": "alice@work.example",
    "subject": "Quarterly update",
    "text_body": "Hello from xgd-mail.",
    "html_body": "<p>Hello from <strong>xgd-mail</strong>.</p>"
  }'
```

服务会通过该邮箱账号的 SMTP 配置发送邮件，并在本地保存一条已发送邮件记录。

## 同步收件箱

第一版采用手动同步：

```bash
curl -sS -X POST "$API/mailboxes/1/sync" \
  -H "Authorization: Bearer $ACCESS_TOKEN"
```

服务会通过 IMAP 导入最近的邮件到本地 SQLite 视图，并避免重复导入已存在的邮件。

## 查看邮件

查看所有本地邮件：

```bash
curl -sS "$API/messages" \
  -H "Authorization: Bearer $ACCESS_TOKEN"
```

按邮箱账号查看邮件：

```bash
curl -sS "$API/messages?mailbox_id=1" \
  -H "Authorization: Bearer $ACCESS_TOKEN"
```

查看单封邮件：

```bash
curl -sS "$API/messages/1" \
  -H "Authorization: Bearer $ACCESS_TOKEN"
```

单封邮件详情会包含附件元数据。

## 删除邮件

默认是本地删除，只会把邮件从本服务的本地视图中移除，不会删除外部邮箱中的真实邮件：

```bash
curl -sS -X DELETE "$API/messages/1" \
  -H "Authorization: Bearer $ACCESS_TOKEN"
```

远端删除必须显式请求：

```bash
curl -sS -X DELETE "$API/messages/1?remote=true" \
  -H "Authorization: Bearer $ACCESS_TOKEN"
```

远端删除会尝试通过 IMAP 删除外部邮箱中的邮件，然后再标记本地邮件为已删除。

## 附件

上传附件到一封本地邮件：

```bash
curl -sS -X POST "$API/messages/1/attachments" \
  -H "Authorization: Bearer $ACCESS_TOKEN" \
  -F "file=@./note.txt"
```

下载附件：

```bash
curl -L "$API/attachments/1" \
  -H "Authorization: Bearer $ACCESS_TOKEN" \
  -o note.txt
```

附件文件保存在 `ATTACHMENT_STORAGE_DIR` 下；SQLite 只保存附件元数据和文件路径。

## Scopes

默认登录会返回全部邮件相关 scope：

- `mail:accounts`
- `mail:send`
- `mail:read`
- `mail:delete`
- `mail:sync`

也可以在 `/auth/token` 请求中传入 `scope`，获取受限 token：

```bash
curl -sS -X POST "$API/auth/token" \
  -H "Content-Type: application/x-www-form-urlencoded" \
  -d "username=alice@example.com" \
  -d "password=correct horse battery staple" \
  -d "scope=mail:read"
```

受限 token 只能调用其 scope 允许的接口。

## 测试

```bash
uv run pytest
```

当前预期结果：

```text
17 passed
```

## 说明

- 这个服务不是完整的 SMTP/IMAP 邮件服务器。
- 收件功能指的是从已连接的邮箱账号进行 IMAP 同步。
- 邮箱凭据会先加密，再存入 SQLite。
- 尽量使用邮箱服务商提供的应用专用密码。
