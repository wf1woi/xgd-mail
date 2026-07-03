# Mail Service Context

This context describes the language for a standalone mail service that can later be adapted into a larger project service. It focuses on users managing mailbox accounts, synchronising messages, sending mail, and controlling local message state through APIs.

## Language

**User**:
A person who signs in to the mail service and owns mailbox accounts.
_Avoid_: Mail account, mailbox, customer

**Mailbox Account**:
An external email account that a user has connected to the mail service.
_Avoid_: User account, email, inbox account

**Message**:
An email item that belongs to a mailbox account and can be viewed, sent, synchronised, or deleted.
_Avoid_: Mail record, letter, notification

**Attachment**:
A file associated with a message.
_Avoid_: Upload, blob

**Synchronisation**:
The act of importing messages from a mailbox account into the mail service's local view.
_Avoid_: Receive, pull, fetch

**Local Deletion**:
A deletion that hides or removes a message from the mail service's local view without deleting it from the external mailbox.
_Avoid_: Delete, remove

**Remote Deletion**:
A deletion that attempts to delete the message from the external mailbox as well as the local view.
_Avoid_: Permanent delete, real delete

**Sent Message**:
A message sent through one of the user's mailbox accounts and retained as part of the user's mail history.
_Avoid_: Outbound record, send log

## Relationships

- A **User** owns one or more **Mailbox Accounts**
- A **Mailbox Account** belongs to exactly one **User**
- A **Mailbox Account** contains zero or more **Messages**
- A **Message** belongs to exactly one **Mailbox Account**
- A **Message** may have zero or more **Attachments**
- A **Sent Message** is a **Message** created by sending mail through a **Mailbox Account**
- **Local Deletion** affects the mail service's view of a **Message**
- **Remote Deletion** affects the external mailbox associated with a **Mailbox Account**
- **Synchronisation** imports **Messages** for a **Mailbox Account**

## Example dialogue

> **Dev:** "When a **User** deletes a **Message**, should we remove it from the real email inbox?"
> **Domain expert:** "No. The default is **Local Deletion**. Use **Remote Deletion** only when the API call explicitly asks for it."

## Flagged ambiguities

- "Account" can mean **User** or **Mailbox Account**. Resolved: **User** is the service identity; **Mailbox Account** is the external email account connected by that user.
- "Receive mail" can imply running a full mail server. Resolved: the domain term is **Synchronisation**, meaning importing mail from a connected **Mailbox Account** into the service's local view.
- "Delete mail" can mean local removal or external mailbox deletion. Resolved: use **Local Deletion** for the default behaviour and **Remote Deletion** when the external mailbox is affected.
