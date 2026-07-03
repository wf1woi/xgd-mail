# Encrypt mailbox credentials at rest

Mailbox account credentials will be encrypted before being stored in SQLite. This avoids making the reference service teach unsafe credential handling while keeping the first version simpler than integrating a production KMS or Vault.

## Considered Options

- Store mailbox credentials in plaintext
- Encrypt credentials using an application secret
- Require an external KMS or Vault from the first version

## Consequences

Local development remains simple, but deployments must protect and rotate the application secret carefully because it controls access to stored mailbox credentials.
