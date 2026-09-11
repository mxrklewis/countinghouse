# ADR-0004: Stripe ids as text keys, personal data encrypted

- Status: Accepted
- Date: 2026-10-27

## Context
The old ingestion swapped Stripe ids for hashed UUIDs "for security". That lost the original id and made support and reconciliation painful.
A Stripe id is not a secret: it grants nothing without the API key. What is sensitive is personal data and credentials.

## Decision
Stripe ids stay as `TEXT` primary keys. Each customer also gets an internal uuid, which the API uses.
Name, email and phone are Fernet-encrypted. Keyed HMAC hashes let us group and join without decrypting. `email_domain` is stored as plain text
because accounts depend on it. All keys come from one `MASTER_KEY` through HKDF, with a separate subkey for each purpose (encrypting and hashing).

## Consequences
+ A row can be traced straight back to the Stripe dashboard.
+ A database leak exposes no readable personal data without the master key.
- Rotating `MASTER_KEY` needs a job that re-encrypts and re-hashes everything. It is not built.
- The plain `email_domain` reveals the company domain of customers.

## Alternatives considered
- *Hashing the ids*: hides nothing useful and costs us the ability to debug.
- *Encrypting the whole disk only*: does not protect against someone with SQL access.

## Update (2026-10-30)
The raw copy of every Stripe payload (`raw_stripe_objects`, kept through a whitelist) was removed. Nothing read it and there was no way to replay from it.
The table is not part of the current migrations at all.

## Update (second naming round)
The salt used when deriving the subkeys changed from `stripe-intel/v1` to `stripe-intel`. The derived keys are different, so anything
encrypted or hashed with the old salt cannot be read or matched with the new one. This is safe only because no database was deployed yet.
**If you ever deploy a database and then change the salt or the master key, you need the re-encrypt and re-hash job above.**
