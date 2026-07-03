# Mail Service Design

This document captures the decisions from the initial planning conversation for `xgd-mail`. The goal is to build a standalone reference mail service first, then reuse or adapt its modules inside a larger project service later.

## Confirmed Direction

- Build a standalone API service for mail operations.
- Use `uv` to manage the project and dependencies.
- Target Python 3.14.
- Start the service with `uv run main.py`.
- Add dependencies with `uv add <package>`.
- Synchronise dependencies with `uv sync`.

## Product Scope

The first version supports:

- user registration and token-based API authentication
- connecting multiple mailbox accounts per user
- sending mail
- synchronising incoming mail
- viewing messages
- deleting messages locally by default
- optionally deleting messages from the external mailbox
- uploading and downloading attachments
- OpenAPI documentation for API consumers

The first version does not try to be:

- a full SMTP/IMAP mail server
- a marketing campaign system
- a background-heavy mail queue product
- a complete third-party OAuth authorisation server
- a hosted object-storage solution

## Architecture Choices

Use FastAPI for the REST API and OpenAPI documentation.

Use SMTP for sending email through a connected mailbox account.

Use IMAP for manual synchronisation of incoming messages from a connected mailbox account.

Use SQLite as the first database.

Use SQLAlchemy so the persistence layer can later move toward PostgreSQL without rewriting the domain model.

Use an OAuth 2.1-style API authentication model:

- `Authorization: Bearer <access_token>`
- access tokens with scopes
- refresh tokens
- API-level scope checks

Use encrypted storage for mailbox credentials in SQLite.

Use the local filesystem for attachment files and SQLite for attachment metadata.

## Data Model Sketch

Core entities:

- `User`
- `MailboxAccount`
- `Message`
- `Attachment`
- `RefreshToken`

Relationships:

- one user has many mailbox accounts
- one mailbox account has many messages
- one message has many attachments

Important security rule:

- every mailbox, message, and attachment access must be scoped to the authenticated user

## Authentication and Scopes

Recommended scopes:

- `mail:accounts` for managing connected mailbox accounts
- `mail:send` for sending mail
- `mail:read` for listing and viewing messages
- `mail:delete` for deleting messages
- `mail:sync` for synchronising a mailbox account

Initial auth endpoints:

- `POST /auth/register`
- `POST /auth/token`
- `POST /auth/refresh`

## Mailbox Account API

Initial endpoints:

- `GET /mailboxes`
- `POST /mailboxes`
- `PATCH /mailboxes/{mailbox_id}`
- `DELETE /mailboxes/{mailbox_id}`
- `POST /mailboxes/{mailbox_id}/sync`

Mailbox account data should include:

- display name
- email address
- SMTP host and port
- SMTP TLS mode
- IMAP host and port
- IMAP TLS mode
- username
- encrypted credential

## Message API

Initial endpoints:

- `GET /messages`
- `GET /messages/{message_id}`
- `POST /messages/send`
- `DELETE /messages/{message_id}`

`DELETE /messages/{message_id}` defaults to local deletion.

`DELETE /messages/{message_id}?remote=true` attempts remote deletion through IMAP.

Sending mail should support:

- multiple `to` recipients
- `cc`
- `bcc`
- `reply_to`
- plain text body
- HTML body
- attachments
- saving the result as a sent message

Synchronisation should initially be manual:

- the client calls `POST /mailboxes/{mailbox_id}/sync`
- the service imports the latest messages from IMAP
- imported messages are cached locally
- viewing messages reads from the local database

## Attachment Storage

Store attachment files under a local storage directory, for example:

```text
storage/attachments/
```

Store only metadata and paths in SQLite:

- original filename
- content type
- file size
- storage path
- owning message

## Open Questions For Implementation

These are intentionally left for implementation-time defaults unless the project needs stricter behaviour:

- exact token lifetime
- password complexity rules
- maximum attachment size
- maximum number of messages imported per sync
- whether to parse only recent messages or support historical pagination
- whether remote deletion should move to trash or permanently delete
- whether sent messages should also be uploaded to the remote Sent folder
