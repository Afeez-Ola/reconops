# How we arrived at the solution

This is a record of the design reasoning developed by the project owner in a guided discussion on December 22, 2026. AI assistance implemented and tested the selected rules. It is not a transcript and does not claim experience operating a live fund or custodian system.

## 1. Financial problem and reconciliation
**Decision:** Compare the fund and custodian snapshots on account and trade ID, then economic attributes (instrument, quantity, execution reference, side, price, currency and timestamp).

**Why:** Two apparently different balances may be different records, or records measured at different times. Validation precedes correction. A two-way comparison detects trades missing from either side. A share quantity mismatch is a distinct category.

**Alternatives considered:** Match on stock name alone; compare only fund-to-custodian. Both can hide missing records or incorrectly treat unrelated transactions as equivalent.

**Implementation:** `reconcile.py` combines SQLite joins and Python comparisons. Demo 101 matches; 102 is a quantity mismatch; 103/104 are absent on opposite sides.

## 2. Identity mapping and broker evidence
**Decision:** A different internal trade ID may represent the same transaction. Compare a broker execution reference, timestamp and economic identity. If the mapping is unique and consistent, present a candidate to review. Never silently force a match.

**Why:** A fund may transact the same instrument repeatedly. The shared execution reference and corroborating data are more useful than instrument alone. Multiple candidate records are ambiguous.

**Decision:** Consult broker execution evidence when fund and custodian quantities disagree. If the three values are 200, 180 and 190, prepare a verification request to the custodian and record its reply. Corrections are proposals, not automatic writes.

**Why:** The custodian is not automatically right; neither is a single broker record in isolation. Partial executions, delayed data and trade amendments may change the correct interpretation.

## 3. Exception ticket design
The project owner identified creator, timestamp, description, evidence from the broker, and SLA as essential fields. Account, identifiers, owner, exposure, status, verification and correction history were added so the recipient has sufficient context.

Ticket workflow:
```mermaid
stateDiagram-v2
    [*] --> OPEN
    OPEN --> AWAITING_VERIFICATION
    AWAITING_VERIFICATION --> AWAITING_VERIFICATION: conflicting evidence
    AWAITING_VERIFICATION --> VERIFIED: broker and custodian agree
    VERIFIED --> PENDING_APPROVAL: propose correction
    PENDING_APPROVAL --> APPROVED_FOR_CORRECTION: independent supervisor
    APPROVED_FOR_CORRECTION --> PENDING_CLOSURE: fresh match observed
    PENDING_CLOSURE --> CLOSED: both sides confirm
    PENDING_CLOSURE --> OPEN: discrepancy reappears
```
A fresh explicit matched record may move other active tickets to pending closure; disappearance alone is not evidence. Source corrections are deliberately outside the prototype. Custodian changes are externally owned requests, never local writes.

## 4. Priorities, SLA and operational risk
**Owner's decisions:** priority should vary with amount and time remaining until settlement; a small urgent break should escalate.

Illustrative policy selected:
- < €1,000: low, 24-hour SLA
- €1,000–99,999.99: medium, 4 hours
- ≥ €100,000 or unknown exposure: high, 1 hour
- Time to cutoff ≤4 h: at least medium; ≤1 h: high
- Use the higher priority and earliest deadline. Reassessment can shorten but not silently extend the deadline.
- Convert using explicit FX rates, not mixed currency notionals; quantity-break exposure equals absolute quantity gap × recorded execution price × FX rate.
- €55,350 in the sample dashboard is sum of known indicative issue notionals, not a financial loss calculation, net exposure or regulatory reporting.

Values and cutoffs are fictional, not institution policy or live market data.

## 5. Recurring runs and idempotency
**Owner's initial approach:** label issue types, update existing tickets, and introduce a 5–10-minute interval to limit repeats.

**Refinement:** a time gap alone cannot prevent races. Use a stable key (account, fund ID, custodian ID, exception type) and a unique index for active issues. Use a transaction and a run/issue observation key. Distinguish the class (same process) from the instance (same unresolved issue). Reappearance after closure is a new issue episode.

**Evidence:** concurrent-create test uses 16 attempts and asserts one active ticket. Duplicate run observation does not add another event. Subsequent observations preserve SLA. Complex remapping and changes of exception category across runs remain backlog items.

## 6. Manager dashboard
The owner wanted SLA listing, awaiting approvals and open tickets without analyst activity. Dashboard includes those queues and known unresolved indicative EUR exposure.

Inactivity threshold varies with priority: 25% of effective SLA, measured since last meaningful analyst action or creation. Automated observations do not count as human progress. A shorter settlement deadline shortens that window.

## 7. Authentication, directory onboarding and segregation of duties
The owner proposed role assignment through a trusted employee directory similar to enterprise access management, rather than user-selectable supervisor roles.

**Trust boundary:** a name isn't authentication. An employee must be in the trusted fictional HR roster, match employee ID/first name/last name/preapproved contact email, prove control of that email with a limited-use verification code, then choose a password. The employee cannot supply the role or account. The same transaction provisions the corporate login alias and membership. Duplicate display names receive unique aliases. No password is emailed.

The fictional domain `recon.example` deliberately has no real mail service. The local outbox models a verification/credential-delivery adapter, not an actual domain mailbox. Actual production email/account provisioning would require a verified employer roster, administered identity/domain, authorized Microsoft Entra ID/Google Workspace or comparable provider integration and operational controls.

Role matrix:

| Role | Read scoped account | Investigate assigned/queued | Propose | Approve | Closure confirmation |
|---|---|---|---|---|---|
| Fund analyst | Yes | Yes | Yes | No | Fund side |
| Supervisor | Yes | No | No | Yes, independent | No |
| Custodian analyst | Yes, demo account scope | No | No | No | Custodian side |
| Auditor | Yes | No | No | No | No |

An app must enforce these checks in protected backend actions, not merely hide browser controls. Login proves identity; permission comes from directory. Each protected request rechecks session, role, account and active roster status. Audit entries cannot be edited or deleted via normal SQLite operations. Production must separately protect audit retention against privileged infrastructure admins, integrate authenticated roles and enforce institution-specific data partitions.

## 8. Testing and controlled delivery
All values and users are fictional. Tests cover known and ambiguous data, contradictory evidence, missing trades, SLA thresholds, deduplication including concurrency, two-party closure, role denial, identity verification, code expiration, retries, password hashing, alias collision, cross-account isolation and web actions. The final project includes a local HTTP smoke test. Real institution links, real accounts, transfers, portfolio pricing, external messages and ledger writes were not performed.

## 9. Record workspace, waiting stages and proof
The owner wanted a ServiceNow-style record rather than a JSON dump, and asked to clearly separate completed, waiting and not-started steps. The ticket workspace now presents labeled fields, source comparison, resolution, workflow progression and actual activity history. Planned stages never invent a timestamp for actions not completed. Pending approval is explicitly waiting on an independent supervisor. A separate history shows recorded events.

The user also requested image proof. In the public read-only preview, a selected image remains an in-memory browser preview only: no server upload, real proof retention or public sharing. In the local authenticated portal, authorized assigned fund analysts and scoped custodian analysts can attach PNG/JPEG/WebP demo proof to active tickets, bounded by file size/count; bytes, metadata/hash and an append-only event are stored in SQLite. Other-account access and unauthorized attachment creation are blocked. A proof is supporting evidence, not automatic approval or a ledger correction. Production would require malware scanning, full media validation, protected object storage, retention policy and isolated access controls.

## 10. Supervisor reports and knowledge book
The owner requested daily reporting (tickets, SLA and approvals) for supervisors and a knowledge book for new analysts. The local portal only generates a scoped current-day UTC report for a supervisor, with CSV export. The report states the current snapshot and counts today's created/closed and current active tickets; we do not claim a historical SLA reconstruction. The public dashboard shows only an illustrative report.

The knowledge book combines reusable rule-based investigation playbooks with case summaries generated from accessible ticket histories. Open/in-progress tickets are labeled investigation only. Only a closed case with matching observation plus dual confirmations is treated as a verified closure example. Analysts can search by recurring issue or identifier and inspect a source case; new cases must still be investigated independently. A production knowledge process would add editorial approval, sanitization and versioning before wider distribution.

## 11. Agent-assisted communication
The owner chose to predefine and approve external query templates, use five-minute reminders and escalate to the relevant supervisor with the original analyst copied after 15 minutes without approval. The owner also chose to retain counterparty confirmation and proof, but not let the agent advance the financial ticket. Diagnosis should present alternative explanations with evidence to avoid blind spots. The implementation uses deterministic task-agent roles, exact-message hash approvals, synthetic outbox/replies, correlated proof and an independent reviewer boundary. See [agent workflow design](AGENT_WORKFLOW.md).

## Evidence-led intelligence (v0.8)
In the next design exercise, the owner considered how AI could add value beyond standard ticket automation:
- Fifty related quantity breaks within ten minutes: propose one parent problem, keep every individual child and deadline, and investigate a possible shared cause.
- A release preceding the breaks: test the relationship before suggesting rollback.
- Two 30-minute deadlines with 45-minute and five-minute typical durations: launch the long external confirmation request first, then resolve the ready task while waiting.
- Contradictory email and settlement report: highlight both pieces of evidence and request clarification through the approved communication route.
- Similar historical incident: compare relevant circumstances and only recommend its procedure; never automatically reuse a correction.
- Independent validator: challenge the investigation recommendation against primary evidence before human review.
- Recurrence: categorize problems in the knowledge book, recommend prevention and track outcomes. Normalize break rates by transaction volume as well as share of all breaks.

The six-capability implementation and limitations are documented in [Operations intelligence workflow](INTELLIGENCE_WORKFLOW.md).

## Live integrations (v0.9)
The owner selected actual LLM inference and a financial API in paper mode, rather than a production financial system. Keep brokerage data out of public views and out of model requests; run inference on synthetic evidence with checked source references; preserve the independent quantity check and human approval boundary. The paper adapter is limited to fixed read-only endpoints. See [live lab](LIVE_LAB.md).
