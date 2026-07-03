# xgd-mail

[中文文档](./README.zh-CN.md)

Standalone API mail service built with FastAPI, SQLite, SQLAlchemy, and `uv`.

This project is a reference implementation for later integration into a larger service. It supports multiple users, OAuth-style bearer tokens with scopes, encrypted mailbox credentials, SMTP sending, IMAP synchronisation, local message storage, local and remote deletion, and attachment upload/download.

## Requirements

- Python 3.14
- uv

## Install

```bash
uv sync
```

## Configure

Create a local `.env` file or export the same variables in your shell:

```bash
APP_SECRET_KEY="replace-with-a-long-random-secret-at-least-32-chars"
DATABASE_URL="sqlite:///./xgd-mail.db"
ATTACHMENT_STORAGE_DIR="storage/attachments"
```

`APP_SECRET_KEY` signs JWTs and encrypts mailbox credentials. Keep it private. If it changes, previously stored encrypted mailbox passwords cannot be decrypted.

## Run

```bash
uv run main.py
```

The API starts at:

```text
http://127.0.0.1:8000
```

OpenAPI docs:

```text
http://127.0.0.1:8000/docs
```

Frontend console:

```text
http://127.0.0.1:8000/
```

## Quick Start

Set a shell variable for the API base URL:

```bash
API="http://127.0.0.1:8000"
```

Register a user:

```bash
curl -sS -X POST "$API/auth/register" \
  -H "Content-Type: application/json" \
  -d '{
    "email": "alice@example.com",
    "password": "correct horse battery staple"
  }'
```

Log in and save tokens:

```bash
TOKEN_RESPONSE=$(curl -sS -X POST "$API/auth/token" \
  -H "Content-Type: application/x-www-form-urlencoded" \
  -d "username=alice@example.com" \
  -d "password=correct horse battery staple")

ACCESS_TOKEN=$(printf "%s" "$TOKEN_RESPONSE" | uv run python -c 'import json,sys; print(json.load(sys.stdin)["access_token"])')
REFRESH_TOKEN=$(printf "%s" "$TOKEN_RESPONSE" | uv run python -c 'import json,sys; print(json.load(sys.stdin)["refresh_token"])')
```

Check the current user:

```bash
curl -sS "$API/auth/me" \
  -H "Authorization: Bearer $ACCESS_TOKEN"
```

Refresh the access token:

```bash
curl -sS -X POST "$API/auth/refresh" \
  -H "Content-Type: application/json" \
  -d "{\"refresh_token\":\"$REFRESH_TOKEN\"}"
```

Refresh tokens rotate. After refresh succeeds, use the new `refresh_token` from the response.

## Add A Mailbox Account

Use an app password or mailbox-specific password from your email provider. Do not use your main account password unless your provider explicitly requires it.
For non-ASCII mailbox login credentials, the service uses UTF-8 `AUTH PLAIN` where the mail provider supports it. Provider-generated app passwords are still recommended because they are designed for SMTP/IMAP API access.
The example hosts below are placeholders. Replace them with real SMTP and IMAP hosts from your email provider before sending or synchronising mail.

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

List mailbox accounts:

```bash
curl -sS "$API/mailboxes" \
  -H "Authorization: Bearer $ACCESS_TOKEN"
```

Update a mailbox account:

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

Delete a mailbox account and its local messages:

```bash
curl -sS -X DELETE "$API/mailboxes/1" \
  -H "Authorization: Bearer $ACCESS_TOKEN"
```

## Send Mail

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

The service sends through the mailbox account's SMTP settings and saves a local Sent Message.

## Synchronise Incoming Mail

Synchronisation is manual in this first version:

```bash
curl -sS -X POST "$API/mailboxes/1/sync" \
  -H "Authorization: Bearer $ACCESS_TOKEN"
```

The service imports recent IMAP messages into the local SQLite view and avoids duplicating messages already imported.

## Read Messages

List all local messages:

```bash
curl -sS "$API/messages" \
  -H "Authorization: Bearer $ACCESS_TOKEN"
```

List messages for one mailbox account:

```bash
curl -sS "$API/messages?mailbox_id=1" \
  -H "Authorization: Bearer $ACCESS_TOKEN"
```

Read one message:

```bash
curl -sS "$API/messages/1" \
  -H "Authorization: Bearer $ACCESS_TOKEN"
```

The message detail response includes attachment metadata.

## Delete Messages

Local deletion is the default. It removes the message from this service's local view and does not delete it from the external mailbox:

```bash
curl -sS -X DELETE "$API/messages/1" \
  -H "Authorization: Bearer $ACCESS_TOKEN"
```

Remote deletion must be requested explicitly:

```bash
curl -sS -X DELETE "$API/messages/1?remote=true" \
  -H "Authorization: Bearer $ACCESS_TOKEN"
```

Remote deletion attempts to delete the message from the external mailbox through IMAP, then marks it deleted locally.

## Attachments

Upload an attachment to a local message:

```bash
curl -sS -X POST "$API/messages/1/attachments" \
  -H "Authorization: Bearer $ACCESS_TOKEN" \
  -F "file=@./note.txt"
```

Download an attachment:

```bash
curl -L "$API/attachments/1" \
  -H "Authorization: Bearer $ACCESS_TOKEN" \
  -o note.txt
```

Attachment files are stored under `ATTACHMENT_STORAGE_DIR`; SQLite stores metadata and paths.

## Scopes

Default login returns all mail scopes:

- `mail:accounts`
- `mail:send`
- `mail:read`
- `mail:delete`
- `mail:sync`

Request a limited token by passing `scope` to `/auth/token`:

```bash
curl -sS -X POST "$API/auth/token" \
  -H "Content-Type: application/x-www-form-urlencoded" \
  -d "username=alice@example.com" \
  -d "password=correct horse battery staple" \
  -d "scope=mail:read"
```

A limited token can only call endpoints requiring its scopes.

## Test

```bash
uv run pytest
```

Current expected result:

```text
17 passed
```

## Notes

- This service is not a full SMTP/IMAP mail server.
- Incoming mail means IMAP Synchronisation from a connected Mailbox Account.
- Mailbox credentials are encrypted before being stored in SQLite.
- Use provider-specific app passwords when possible.
