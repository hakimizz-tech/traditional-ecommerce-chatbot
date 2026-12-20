# ADR 0002: Opaque Server-Side Action Tokens

* **Status:** Accepted
* **Date:** 2026-12

## Context

Interactive chat navigation presents buttons that advance the conversation state machine or trigger follow-up actions (filtering, stock checks, tracking lookups, handoffs). Sending raw internal node identifiers, SKUs, or client-editable payloads exposes internal structure and creates tampering, replay, and stale-action risks—especially when a user clicks an old button rendered several turns earlier or across different sessions.

## Decision

Represent client-clickable action payloads with **opaque server-side action tokens** managed through `TokenStore` (`ValkeyTokenStore`):

* Tokens use the `tok_` prefix followed by a URL-safe random string.
* Raw tokens are never stored in Valkey; only their **SHA-256 hash** is stored and compared on lookup.
* Tokens are stored in the dedicated `noeviction` session Valkey instance (`VALKEY_SESSION_URL`) with a default TTL of `1800` seconds (aligned with `SESSION_TTL_SECONDS`).
* Tokens are tracked in a per-session index so `revoke_for_session` can invalidate associated keys in batches of `500` (used on session resets and privacy erasure via `DELETE /v1/privacy/data`).

## Consequences

### Positive

* Clients cannot forge, mutate, or guess internal action parameters, node transitions, or object identifiers.
* Immediate server-side revocation works reliably on logout, session reset, and data-erasure requests.
* Payloads stay short, deterministic, and uniform across widget and messaging channel renderers.
* Expired or revoked tokens fail closed without executing stale state transitions.

### Trade-offs

* Every button interaction performs a Valkey lookup rather than pure stateless verification.
* Session Valkey memory must be sized and monitored under `noeviction` (see ADR 0004) so active tokens are not evicted or rejected before their TTL elapses.

## Alternatives Considered

* **Signed stateless tokens (HMAC/JWT):** Avoids a Valkey lookup, but still leaks readable claims unless encrypted, increases button payload size, and cannot be revoked early without introducing a server-side denylist.
* **Raw action strings from the client:** Simplest to implement, but invites parameter tampering, tightly couples rendered client messages to internal graph identifiers, and risks stale actions firing after state changes.
