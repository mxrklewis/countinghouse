# ADR-0004: Stripe ids as text keys, PII encrypted

- Status: Accepted


## Context
The old ingestion replaced Stripe ids with hashed UUIDs for "security", which lost the original id and made support and reconciliation difficult.
A Stripe id is not a secret (it grants nothing without the API key); the sensitive data is personal data and credentials.

## Decision
Stripe ids stay as `TEXT` primary keys. Each customer also has an internal uuid used by the API. Name, email and phone are Fernet-encrypted;
keyed HMAC hashes allow grouping/joins; `email_domain` is stored plain because accounts depend on it. Raw payloads are stored through a whitelist.
Keys come from one `MASTER_KEY` via HKDF (purpose-bound subkeys).

## Consequences
+ Rows can be traced to the Stripe dashboard.
+ A database leak exposes no readable personal data without the master key.
- Rotating `MASTER_KEY` needs a re-encrypt/re-hash job (not built).
- Plain `email_domain` reveals the company domain of customers.

## Alternatives considered
- *Hashing ids*: obscures nothing useful, costs debuggability.
- *Encrypt the whole database only (disk level)*: does not protect against SQL-level access.
