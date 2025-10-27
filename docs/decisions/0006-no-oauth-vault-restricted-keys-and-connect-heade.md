# ADR-0006: No OAuth vault; restricted keys and Connect headers

- Status: Accepted


## Context
The old project ran its own OAuth vault. Per-tenant OAuth token management is operational and security burden. Stripe has also moved away from
OAuth access/refresh tokens (legacy Connect extensions are deprecated; the connected account id plus the platform key is used instead), and
Okta-style identity providers authenticate *your users*, they do not store third-party tokens.

## Decision
A tenant connects with either a read-only restricted key (`rk_...`, encrypted at rest; full `sk_` keys are refused) or, for Connect platforms, a connected
account id used with the platform key in the `Stripe-Account` header. No token vault. API authentication is a static admin key plus `X-Tenant-ID`,
isolated in `core/security.py` so an identity provider can replace it.

## Consequences
+ Almost nothing to operate; the secret surface is one encrypted column.
- A pasted key is a manual onboarding step (no one-click "Connect with Stripe" flow yet).
- The static admin key is not per-user. Add an IdP before end users call the API.

## Alternatives considered
- *Build/keep a vault*: heavy, and the tokens it stores are being phased out.
- *Okta as the vault*: wrong tool (identity, not third-party credential storage).
- *Managed integration-auth service (e.g. Nango-style)*: viable later if more integrations are added; unnecessary for one provider.
