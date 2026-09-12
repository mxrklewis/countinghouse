# ADR-0006: No OAuth vault: restricted keys and the Connect header

- Status: Accepted
- Date: 2026-10-27

## Context
The old project ran its own OAuth vault. Managing OAuth tokens per tenant is a real operational and security burden.
Stripe has also moved away from OAuth access and refresh tokens (the old Connect extensions are deprecated; you use the connected account id plus the platform key),
and identity providers like Okta sign in *your* users. They do not store third-party tokens.

## Decision
A tenant connects with either a read-only restricted key (`rk_...`, encrypted at rest; full `sk_` keys are refused) or, for Connect platforms,
a connected account id used with the platform key in the `Stripe-Account` header. There is no token vault. API authentication is a static admin key
plus `X-Tenant-ID`, kept in `core/security.py` so an identity provider can replace it later.

## Consequences
+ Almost nothing to operate. The secret surface is one encrypted column.
- Pasting a key is a manual onboarding step. There is no one-click "Connect with Stripe" yet.
- The static admin key belongs to no one in particular. Add an identity provider before end users call the API.

## Alternatives considered
- *Build or keep a vault*: heavy, and the tokens it would store are being phased out.
- *Okta as the vault*: the wrong tool. It handles identity, not storing third-party credentials.
- *A managed integration-auth service (Nango and similar)*: possible later if more integrations arrive. Not needed for one provider.
