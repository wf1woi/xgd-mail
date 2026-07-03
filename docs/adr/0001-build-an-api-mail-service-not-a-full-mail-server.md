# Build an API mail service, not a full mail server

We will build `xgd-mail` as a standalone API mail service that sends through SMTP and synchronises incoming mail through IMAP. We are not building a full SMTP/IMAP server because that would pull in domain MX records, inbound delivery, anti-spam controls, TLS policy, DKIM/SPF/DMARC, queueing, and operational complexity before the project has proved its core API shape.

## Considered Options

- API service using SMTP and IMAP
- Full mail server that receives external delivery directly
- Wrapper around a third-party mail gateway

## Consequences

This keeps the first version suitable as reference code for later project integration, but receiving mail means synchronising from an existing mailbox account rather than accepting direct inbound delivery.
