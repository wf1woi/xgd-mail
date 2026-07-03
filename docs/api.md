# xgd-mail API 文档

## 基础信息

| 项目 | 说明 |
|------|------|
| 基础 URL | `http://127.0.0.1:8000` |
| 交互式文档 | `http://127.0.0.1:8000/docs` |
| 认证方式 | `Authorization: Bearer <access_token>` |
| 默认 scopes | `mail:accounts mail:read mail:send mail:delete mail:sync` |

---

## 认证

### 1. 用户注册

**请求**

```
POST /auth/register
Content-Type: application/json
```

**请求体参数**

| 字段 | 类型 | 必填 | 说明 |
|------|------|------|------|
| `email` | string | 是 | 用户邮箱，用于登录 |
| `password` | string | 是 | 登录密码，至少 8 位 |

**请求示例**

```bash
curl -X POST http://127.0.0.1:8000/auth/register \
  -H "Content-Type: application/json" \
  -d '{
    "email": "user@example.com",
    "password": "your-password"
  }'
```

**响应状态码**

| 状态码 | 说明 |
|--------|------|
| 201 | 注册成功 |
| 409 | 邮箱已注册 |

**响应示例（201）**

```json
{
  "id": 1,
  "email": "user@example.com"
}
```

**字段说明**

| 字段 | 类型 | 说明 |
|------|------|------|
| `id` | integer | 用户 ID |
| `email` | string | 用户邮箱 |

**错误响应示例（409）**

```json
{
  "detail": "Email already registered"
}
```

---

### 2. 用户登录

**请求**

```
POST /auth/token
Content-Type: application/x-www-form-urlencoded
```

**请求体参数**

| 字段 | 类型 | 必填 | 说明 |
|------|------|------|------|
| `username` | string | 是 | 用户邮箱 |
| `password` | string | 是 | 登录密码 |
| `scope` | string | 否 | 空格分隔的 scope，默认全部 |

**请求示例**

```bash
curl -X POST http://127.0.0.1:8000/auth/token \
  -H "Content-Type: application/x-www-form-urlencoded" \
  -d "username=user@example.com" \
  -d "password=your-password" \
  -d "scope=mail:accounts mail:read mail:send mail:delete mail:sync"
```

**响应状态码**

| 状态码 | 说明 |
|--------|------|
| 200 | 登录成功 |
| 401 | 邮箱或密码错误 |
| 400 | 请求的 scope 不被支持 |

**响应示例（200）**

```json
{
  "access_token": "eyJhbGciOiJIUzI1NiIs...",
  "refresh_token": "d8f2a1b3...",
  "token_type": "bearer",
  "scope": "mail:accounts mail:read mail:send mail:delete mail:sync"
}
```

**字段说明**

| 字段 | 类型 | 说明 |
|------|------|------|
| `access_token` | string | 访问令牌，后续请求放在 `Authorization: Bearer` 中 |
| `refresh_token` | string | 刷新令牌，用于获取新的 access_token |
| `token_type` | string | 固定为 `bearer` |
| `scope` | string | 实际授予的 scope 列表 |

**错误响应示例（401）**

```json
{
  "detail": "Invalid email or password"
}
```

---

### 3. 刷新 Token

**请求**

```
POST /auth/refresh
Content-Type: application/json
```

**请求体参数**

| 字段 | 类型 | 必填 | 说明 |
|------|------|------|------|
| `refresh_token` | string | 是 | 登录时返回的 refresh_token |

**请求示例**

```bash
curl -X POST http://127.0.0.1:8000/auth/refresh \
  -H "Content-Type: application/json" \
  -d '{
    "refresh_token": "d8f2a1b3..."
  }'
```

**响应状态码**

| 状态码 | 说明 |
|--------|------|
| 200 | 刷新成功 |
| 401 | refresh_token 无效或已过期 |

**响应示例（200）**

与 `/auth/token` 返回结构相同。

---

### 4. 获取当前用户

**请求**

```
GET /auth/me
Authorization: Bearer <access_token>
```

**请求示例**

```bash
curl -X GET http://127.0.0.1:8000/auth/me \
  -H "Authorization: Bearer eyJhbGciOiJIUzI1NiIs..."
```

**响应状态码**

| 状态码 | 说明 |
|--------|------|
| 200 | 成功 |
| 401 | 未认证或 token 无效 |

**响应示例（200）**

```json
{
  "id": 1,
  "email": "user@example.com"
}
```

---

## 邮箱账号

### 5. 列出邮箱账号

**请求**

```
GET /mailboxes
Authorization: Bearer <access_token>
```

**请求示例**

```bash
curl -X GET http://127.0.0.1:8000/mailboxes \
  -H "Authorization: Bearer eyJhbGciOiJIUzI1NiIs..."
```

**响应状态码**

| 状态码 | 说明 |
|--------|------|
| 200 | 成功 |
| 401 | 未认证 |
| 403 | 缺少 `mail:accounts` scope |

**响应示例（200）**

```json
[
  {
    "id": 1,
    "display_name": "工作邮箱",
    "email": "work@example.com",
    "username": "work@example.com",
    "smtp_host": "smtp.example.com",
    "smtp_port": 465,
    "smtp_tls": true,
    "imap_host": "imap.example.com",
    "imap_port": 993,
    "imap_tls": true
  }
]
```

**字段说明**

| 字段 | 类型 | 说明 |
|------|------|------|
| `id` | integer | 邮箱账号 ID |
| `display_name` | string | 显示名称 |
| `email` | string | 邮箱地址 |
| `username` | string | 登录用户名 |
| `smtp_host` | string | SMTP 服务器地址 |
| `smtp_port` | integer | SMTP 端口 |
| `smtp_tls` | boolean | 是否使用 TLS/STARTTLS |
| `imap_host` | string | IMAP 服务器地址 |
| `imap_port` | integer | IMAP 端口 |
| `imap_tls` | boolean | 是否使用 TLS/STARTTLS |

---

### 6. 创建邮箱账号

**请求**

```
POST /mailboxes
Content-Type: application/json
Authorization: Bearer <access_token>
```

**请求体参数**

| 字段 | 类型 | 必填 | 说明 |
|------|------|------|------|
| `display_name` | string | 是 | 显示名称，1-120 字符 |
| `email` | string | 是 | 邮箱地址 |
| `username` | string | 是 | 登录用户名，通常是完整邮箱地址 |
| `password` | string | 是 | 授权码或应用专用密码 |
| `smtp_host` | string | 是 | SMTP 服务器地址 |
| `smtp_port` | integer | 是 | SMTP 端口，1-65535 |
| `smtp_tls` | boolean | 是 | 是否启用 TLS/STARTTLS |
| `imap_host` | string | 是 | IMAP 服务器地址 |
| `imap_port` | integer | 是 | IMAP 端口，1-65535 |
| `imap_tls` | boolean | 是 | 是否启用 TLS/STARTTLS |

**请求示例**

```bash
curl -X POST http://127.0.0.1:8000/mailboxes \
  -H "Authorization: Bearer eyJhbGciOiJIUzI1NiIs..." \
  -H "Content-Type: application/json" \
  -d '{
    "display_name": "工作邮箱",
    "email": "work@example.com",
    "username": "work@example.com",
    "password": "your-app-password",
    "smtp_host": "smtp.example.com",
    "smtp_port": 465,
    "smtp_tls": true,
    "imap_host": "imap.example.com",
    "imap_port": 993,
    "imap_tls": true
  }'
```

**响应状态码**

| 状态码 | 说明 |
|--------|------|
| 201 | 创建成功 |
| 409 | 该用户下已存在相同 email 的账号 |
| 422 | 请求参数校验失败 |

**响应示例（201）**

```json
{
  "id": 1,
  "display_name": "工作邮箱",
  "email": "work@example.com",
  "username": "work@example.com",
  "smtp_host": "smtp.example.com",
  "smtp_port": 465,
  "smtp_tls": true,
  "imap_host": "imap.example.com",
  "imap_port": 993,
  "imap_tls": true
}
```

---

### 7. 更新邮箱账号

**请求**

```
PATCH /mailboxes/{mailbox_id}
Content-Type: application/json
Authorization: Bearer <access_token>
```

**路径参数**

| 字段 | 类型 | 必填 | 说明 |
|------|------|------|------|
| `mailbox_id` | integer | 是 | 邮箱账号 ID |

**请求体参数**

与创建相同，但所有字段均可选。`password` 留空表示不修改密码。

**请求示例**

```bash
curl -X PATCH http://127.0.0.1:8000/mailboxes/1 \
  -H "Authorization: Bearer eyJhbGciOiJIUzI1NiIs..." \
  -H "Content-Type: application/json" \
  -d '{
    "display_name": "新名称",
    "smtp_host": "smtp.new.example.com"
  }'
```

**响应状态码**

| 状态码 | 说明 |
|--------|------|
| 200 | 更新成功 |
| 404 | 账号不存在或不属于当前用户 |
| 422 | 请求参数校验失败 |

**响应示例（200）**

与创建成功返回结构相同。

---

### 8. 删除邮箱账号

**请求**

```
DELETE /mailboxes/{mailbox_id}
Authorization: Bearer <access_token>
```

**路径参数**

| 字段 | 类型 | 必填 | 说明 |
|------|------|------|------|
| `mailbox_id` | integer | 是 | 邮箱账号 ID |

**请求示例**

```bash
curl -X DELETE http://127.0.0.1:8000/mailboxes/1 \
  -H "Authorization: Bearer eyJhbGciOiJIUzI1NiIs..."
```

**响应状态码**

| 状态码 | 说明 |
|--------|------|
| 204 | 删除成功 |
| 404 | 账号不存在或不属于当前用户 |

**响应示例（204）**

无响应体。

---

### 9. 测试邮箱配置（保存前）

**请求**

```
POST /mailboxes/test
Content-Type: application/json
Authorization: Bearer <access_token>
```

**请求体参数**

与 `POST /mailboxes` 完全相同。

**请求示例**

```bash
curl -X POST http://127.0.0.1:8000/mailboxes/test \
  -H "Authorization: Bearer eyJhbGciOiJIUzI1NiIs..." \
  -H "Content-Type: application/json" \
  -d '{
    "display_name": "工作邮箱",
    "email": "work@example.com",
    "username": "work@example.com",
    "password": "your-app-password",
    "smtp_host": "smtp.example.com",
    "smtp_port": 465,
    "smtp_tls": true,
    "imap_host": "imap.example.com",
    "imap_port": 993,
    "imap_tls": true
  }'
```

**响应状态码**

| 状态码 | 说明 |
|--------|------|
| 200 | 测试完成（无论通过与否） |

**响应示例（200，测试通过）**

```json
{
  "ok": true,
  "imap_ok": true,
  "smtp_ok": true,
  "imap_error": null,
  "smtp_error": null
}
```

**响应示例（200，IMAP 失败）**

```json
{
  "ok": false,
  "imap_ok": false,
  "smtp_ok": true,
  "imap_error": "IMAP authentication failed...",
  "smtp_error": null
}
```

**字段说明**

| 字段 | 类型 | 说明 |
|------|------|------|
| `ok` | boolean | IMAP 和 SMTP 都通过时为 `true` |
| `imap_ok` | boolean | IMAP 测试是否通过 |
| `smtp_ok` | boolean | SMTP 测试是否通过 |
| `imap_error` | string \| null | IMAP 失败原因，通过时为 `null` |
| `smtp_error` | string \| null | SMTP 失败原因，通过时为 `null` |

---

### 10. 测试已保存的邮箱账号

**请求**

```
POST /mailboxes/{mailbox_id}/test
Authorization: Bearer <access_token>
```

**路径参数**

| 字段 | 类型 | 必填 | 说明 |
|------|------|------|------|
| `mailbox_id` | integer | 是 | 邮箱账号 ID |

**请求示例**

```bash
curl -X POST http://127.0.0.1:8000/mailboxes/1/test \
  -H "Authorization: Bearer eyJhbGciOiJIUzI1NiIs..."
```

**响应状态码**

| 状态码 | 说明 |
|--------|------|
| 200 | 测试完成 |
| 404 | 账号不存在或不属于当前用户 |

**响应示例与字段说明**

与 `POST /mailboxes/test` 相同。

---

### 11. 同步邮箱邮件

**请求**

```
POST /mailboxes/{mailbox_id}/sync
Authorization: Bearer <access_token>
```

**路径参数**

| 字段 | 类型 | 必填 | 说明 |
|------|------|------|------|
| `mailbox_id` | integer | 是 | 邮箱账号 ID |

**查询参数**

| 字段 | 类型 | 必填 | 说明 |
|------|------|------|------|
| `force` | boolean | 否 | `true` 时强制更新已存在的本地邮件，默认 `false` |
| `recover_deleted` | boolean | 否 | `true` 时恢复本地已删除的邮件，默认 `false` |
| `limit` | integer | 否 | 同步最近多少封，默认 50；传 `0` 表示同步全部 |

**请求示例**

```bash
# 普通同步，最近 50 封
curl -X POST "http://127.0.0.1:8000/mailboxes/1/sync" \
  -H "Authorization: Bearer eyJhbGciOiJIUzI1NiIs..."

# 同步全部邮件并恢复本地已删除
curl -X POST "http://127.0.0.1:8000/mailboxes/1/sync?force=true&recover_deleted=true&limit=0" \
  -H "Authorization: Bearer eyJhbGciOiJIUzI1NiIs..."
```

**响应状态码**

| 状态码 | 说明 |
|--------|------|
| 200 | 同步成功 |
| 400 | IMAP 认证失败 |
| 404 | 账号不存在或不属于当前用户 |
| 502 | IMAP 同步失败 |

**响应示例（200）**

```json
{
  "imported_count": 3
}
```

**字段说明**

| 字段 | 类型 | 说明 |
|------|------|------|
| `imported_count` | integer | 本次同步处理（新增或更新）的邮件数量 |

---

## 消息

### 12. 列出邮件

**请求**

```
GET /messages
Authorization: Bearer <access_token>
```

**查询参数**

| 字段 | 类型 | 必填 | 说明 |
|------|------|------|------|
| `mailbox_id` | integer | 否 | 只返回指定邮箱账号的邮件 |

**请求示例**

```bash
# 全部邮件
curl -X GET http://127.0.0.1:8000/messages \
  -H "Authorization: Bearer eyJhbGciOiJIUzI1NiIs..."

# 指定邮箱
curl -X GET "http://127.0.0.1:8000/messages?mailbox_id=1" \
  -H "Authorization: Bearer eyJhbGciOiJIUzI1NiIs..."
```

**响应状态码**

| 状态码 | 说明 |
|--------|------|
| 200 | 成功 |
| 403 | 缺少 `mail:read` scope |

**响应示例（200）**

```json
[
  {
    "id": 1,
    "mailbox_id": 1,
    "direction": "incoming",
    "folder": "inbox",
    "subject": "测试邮件",
    "sender": "sender@example.com",
    "to": ["work@example.com"],
    "cc": [],
    "bcc": [],
    "reply_to": null,
    "text_body": "邮件正文",
    "html_body": "<div>邮件正文</div>",
    "attachments": [],
    "remote_message_id": "12345",
    "is_deleted": false,
    "created_at": "2024-01-01T12:00:00+00:00"
  }
]
```

**字段说明**

| 字段 | 类型 | 说明 |
|------|------|------|
| `id` | integer | 邮件 ID |
| `mailbox_id` | integer | 所属邮箱账号 ID |
| `direction` | string | `incoming` 或 `sent` |
| `folder` | string | `inbox`、`sent`、`trash` |
| `subject` | string | 主题 |
| `sender` | string | 发件人地址 |
| `to` | array[string] | 收件人地址列表 |
| `cc` | array[string] | 抄送地址列表 |
| `bcc` | array[string] | 密送地址列表 |
| `reply_to` | string \| null | 回复地址 |
| `text_body` | string \| null | 纯文本正文 |
| `html_body` | string \| null | HTML 正文 |
| `attachments` | array | 附件元数据列表 |
| `remote_message_id` | string \| null | 远程 IMAP message id |
| `is_deleted` | boolean | 是否已本地删除 |
| `created_at` | string | ISO 8601 时间戳 |

---

### 13. 获取单封邮件

**请求**

```
GET /messages/{message_id}
Authorization: Bearer <access_token>
```

**路径参数**

| 字段 | 类型 | 必填 | 说明 |
|------|------|------|------|
| `message_id` | integer | 是 | 邮件 ID |

**请求示例**

```bash
curl -X GET http://127.0.0.1:8000/messages/1 \
  -H "Authorization: Bearer eyJhbGciOiJIUzI1NiIs..."
```

**响应状态码**

| 状态码 | 说明 |
|--------|------|
| 200 | 成功 |
| 404 | 邮件不存在、已删除或不属于当前用户 |

**响应示例与字段说明**

与 `GET /messages` 单条结构相同。

---

### 14. 发送邮件

**请求**

```
POST /messages/send
Content-Type: application/json
Authorization: Bearer <access_token>
```

**请求体参数**

| 字段 | 类型 | 必填 | 说明 |
|------|------|------|------|
| `mailbox_id` | integer | 是 | 用于发送的邮箱账号 ID |
| `to` | array[string] | 是 | 收件人地址列表，至少一个 |
| `cc` | array[string] | 否 | 抄送地址列表 |
| `bcc` | array[string] | 否 | 密送地址列表 |
| `reply_to` | string | 否 | 回复地址 |
| `subject` | string | 是 | 主题，1-500 字符 |
| `text_body` | string | 否 | 纯文本正文 |
| `html_body` | string | 否 | HTML 正文 |

**请求示例**

```bash
curl -X POST http://127.0.0.1:8000/messages/send \
  -H "Authorization: Bearer eyJhbGciOiJIUzI1NiIs..." \
  -H "Content-Type: application/json" \
  -d '{
    "mailbox_id": 1,
    "to": ["recipient@example.com"],
    "cc": [],
    "bcc": [],
    "reply_to": "work@example.com",
    "subject": "主题",
    "text_body": "纯文本正文",
    "html_body": "<div>HTML 正文</div>"
  }'
```

**响应状态码**

| 状态码 | 说明 |
|--------|------|
| 201 | 发送成功 |
| 400 | SMTP 认证失败、收件人被拒、发件人被拒 |
| 404 | 邮箱账号不存在 |
| 422 | 请求参数校验失败 |
| 502 | SMTP 发送失败 |

**响应示例（201）**

```json
{
  "id": 2,
  "mailbox_id": 1,
  "direction": "sent",
  "folder": "sent",
  "subject": "主题",
  "sender": "work@example.com",
  "to": ["recipient@example.com"],
  "cc": [],
  "bcc": [],
  "reply_to": "work@example.com",
  "text_body": "纯文本正文",
  "html_body": "<div>HTML 正文</div>",
  "attachments": [],
  "remote_message_id": null,
  "is_deleted": false,
  "created_at": "2024-01-01T12:00:00+00:00"
}
```

---

### 15. 删除邮件

**请求**

```
DELETE /messages/{message_id}
Authorization: Bearer <access_token>
```

**路径参数**

| 字段 | 类型 | 必填 | 说明 |
|------|------|------|------|
| `message_id` | integer | 是 | 邮件 ID |

**查询参数**

| 字段 | 类型 | 必填 | 说明 |
|------|------|------|------|
| `remote` | boolean | 否 | `true` 时同时从远程 IMAP 删除，默认 `false` |

**请求示例**

```bash
# 仅本地删除
curl -X DELETE http://127.0.0.1:8000/messages/1 \
  -H "Authorization: Bearer eyJhbGciOiJIUzI1NiIs..."

# 同时从远程服务器删除
curl -X DELETE "http://127.0.0.1:8000/messages/1?remote=true" \
  -H "Authorization: Bearer eyJhbGciOiJIUzI1NiIs..."
```

**响应状态码**

| 状态码 | 说明 |
|--------|------|
| 204 | 删除成功 |
| 404 | 邮件不存在、已删除或不属于当前用户 |
| 409 | 远程删除时邮件没有 remote_message_id |
| 502 | 远程删除失败 |

**响应示例（204）**

无响应体。

---

## 附件

### 16. 上传附件

**请求**

```
POST /messages/{message_id}/attachments
Content-Type: multipart/form-data
Authorization: Bearer <access_token>
```

**路径参数**

| 字段 | 类型 | 必填 | 说明 |
|------|------|------|------|
| `message_id` | integer | 是 | 邮件 ID |

**请求体参数**

| 字段 | 类型 | 必填 | 说明 |
|------|------|------|------|
| `file` | file | 是 | 附件文件 |

**请求示例**

```bash
curl -X POST http://127.0.0.1:8000/messages/1/attachments \
  -H "Authorization: Bearer eyJhbGciOiJIUzI1NiIs..." \
  -F "file=@/path/to/report.pdf"
```

**响应状态码**

| 状态码 | 说明 |
|--------|------|
| 201 | 上传成功 |
| 404 | 邮件不存在或不属于当前用户 |

**响应示例（201）**

```json
{
  "id": 1,
  "message_id": 1,
  "filename": "report.pdf",
  "content_type": "application/pdf",
  "size": 10240
}
```

**字段说明**

| 字段 | 类型 | 说明 |
|------|------|------|
| `id` | integer | 附件 ID |
| `message_id` | integer | 所属邮件 ID |
| `filename` | string | 原始文件名 |
| `content_type` | string | MIME 类型 |
| `size` | integer | 文件大小（字节） |

---

### 17. 下载附件

**请求**

```
GET /attachments/{attachment_id}
Authorization: Bearer <access_token>
```

**路径参数**

| 字段 | 类型 | 必填 | 说明 |
|------|------|------|------|
| `attachment_id` | integer | 是 | 附件 ID |

**请求示例**

```bash
curl -X GET http://127.0.0.1:8000/attachments/1 \
  -H "Authorization: Bearer eyJhbGciOiJIUzI1NiIs..." \
  -o report.pdf
```

**响应状态码**

| 状态码 | 说明 |
|--------|------|
| 200 | 成功，返回文件二进制 |
| 404 | 附件不存在、文件缺失或不属于当前用户 |

**响应示例（200）**

文件二进制流，响应头包含：

```
Content-Type: application/pdf
Content-Disposition: attachment; filename="report.pdf"
```

---

## 通用错误

错误响应统一格式：

```json
{
  "detail": "错误描述"
}
```

| 状态码 | 说明 |
|--------|------|
| `400` | 请求参数错误或服务提供商拒绝（如 SMTP/IMAP 认证失败） |
| `401` | 未提供 token 或 token 无效 |
| `403` | token 缺少所需 scope |
| `404` | 资源不存在或不属于当前用户 |
| `409` | 资源冲突 |
| `422` | 请求体参数校验失败 |
| `502` | 外部 SMTP/IMAP 服务器连接或操作失败 |

---

## Scope 说明

| Scope | 权限 |
|-------|------|
| `mail:accounts` | 管理邮箱账号（增删改查、测试连接） |
| `mail:read` | 读取邮件和下载附件 |
| `mail:send` | 发送邮件和上传附件 |
| `mail:delete` | 删除邮件 |
| `mail:sync` | 同步邮箱邮件 |
