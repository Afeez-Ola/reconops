# Architecture and production boundaries

```mermaid
flowchart LR
  F[Fund CSV] --> R[Reconciliation engine]
  C[Custodian CSV] --> R
  B[Broker execution CSV] --> R
  R --> E[Exception classification]
  E --> P[Exposure / SLA calculation]
  P --> DB[(SQLite ticket store)]
  HR[Fictional trusted HR roster] --> O[Verification and provisioning]
  O --> M[Local simulated email outbox]
  O --> ID[(Employee and credential records)]
  ID --> A[Authenticated session + authorization]
  A --> W[Local analyst / supervisor portal]
  W --> DB
  DB --> AUD[Append-only event table]
  DB --> D[Scoped operations dashboard]
```

## Component boundaries

- `reconcile.py`: deterministic synthetic input comparison. No UI, external calls or writes to source data.
- `ticketing.py`: amount, priority, SLA and investigation lifecycle policy.
- `ticket_store.py`: SQLite transactions, active-issue uniqueness, observations, approval and closure event history.
- `dashboard.py`: aggregate query over synthetic tickets, market-exposure approximation, role-independent static report.
- `access.py`: password hashing, opaque expiring session and server operation checks.
- `onboarding.py`: trusted-directory proof workflow, atomic provisioning, fictional corporate alias, code expiration/attempt limits, local simulated email delivery.
- `portal.py`: local HTTP form routes, CSRF token checks, cookie handling, server-side role/account checks, web views. Bound to loopback only. No public hosting, real mail or provider integration.

Data dictionary:
`employees` employee ID, names, preapproved contact, role, account, corporate alias, enabled flag.
`demo_users` login identity, salted PBKDF2 hash, role/account snapshot and enabled flag.
`challenges` opaque ID, approved employee reference, keyed code digest, expiry, attempt count, used flag.
`tickets` current application state, deadline and matching evidence; partial unique index for active key.
`observations` run+issue uniqueness and recorded digest; `events` append-only ticket history; `identity_events` append-only provisioning history.

## Threats and safeguards

- Impersonation / privilege escalation: roster and contact challenge; role cannot be entered by user; server enforces role.
- Guessing codes: random 8 digits, 15-minute expiry, five attempts per challenge, issuance/request limits. Generic response for non-matching roster.
- Duplicate users / alias collisions: atomic transaction, employee and corporate alias uniqueness; password selection by user, not emailed.
- Password leakage: salted PBKDF2 with 600,000 iterations; no password in outbox. Outbox is owner-readable local file only. Runtime database, session data and mail files excluded from source control.
- Session fixation/CSRF: new opaque session after login, server-held access token, HttpOnly/SameSite cookie, per-session form token, bounded input.
- Audit mutation: database triggers reject update/delete/replace through ordinary connections. Database admins can still alter/drop triggers; separate immutable retention required.
- Concurrent duplicate exceptions: SQLite transaction and unique active issue index. No duplicate operations on same run/issue.
- Corrections: proposal only; real broker and custodian proof not assumed; approval independent of proposer; closure requires current matching evidence plus independent confirmations.

## What is not production-ready

This is a portfolio demonstration, not production finance/identity infrastructure. Use a real IdP with MFA, verified HRIS feed, domain provider and authorized provisioning workflow; deliver email via transactional outbox with retry/consumption controls; implement lifecycle revocation/deprovisioning with tested identity synchronization, durable sessions and scalable rate limiting, TLS, stronger operational monitoring, backup/recovery, protected secrets, SOC audit log transport and independent retention. Replace local HTTP server with hardened deployment infrastructure. Never expose the local outbox publicly. Do not send real employee data to this implementation.

The synthetic cutoffs/FX rates are not market calendars; multi-trade allocations, cancellations, corrections, cross-currency settlement and materiality need business validation. The portal has a compact ticket queue and authorized workflow actions, not a public-facing order entry system. External request dispatch, actual source updates, manual new-ticket UI, periodic reconciliation scheduler/integrations and production-readiness review remain follow-on work. The snapshot dashboard has filters; the authenticated portal shows live local state. Demo role changes are offline and not self-service.

## Workspace extensions
- `knowledge.py`: role-scoped current-day operational report, CSV output, searchable playbooks and case history; no historical reconstruction or automatic authoritative knowledge publication for open cases.
- `proofs` SQLite table: attachment ID, ticket/account access via existing ticket relationship, actor, timestamp, content type, size, hash and local image bytes. Proof attachment creates a timestamped event and counts as analyst activity. Public demo image selection uses temporary browser object URLs and does not transmit files.
- Public Worker serves the generated synthetic snapshot, structured record routes (fragment identifiers), local image preview, sample report and knowledge book. No public backend, employee database, secrets or real identity provider.

## v0.8 intelligence boundary
`intelligence.py` is read-only and returns typed synthetic advisory data consumed by the static dashboard generator. It does not modify TicketStore, call a model or transmit email. Independent validation reads original fixture evidence; human authorization and existing correction controls remain separate. See [intelligence workflow](INTELLIGENCE_WORKFLOW.md).
