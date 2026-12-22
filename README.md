# ReconOps — investment operations reconciliation engine

**A financial operations and software engineering portfolio project**: synthetic trades, deterministic reconciliation, exception management, risk-based SLAs, authenticated employee provisioning and a role-scoped operations portal.

Built through a guided business-design exercise: the project owner made the financial-control and system-design decisions, with AI-assisted implementation and testing. This is a local educational demo, not a live financial institution or production identity platform.

## Live demo

[Open the hosted ReconOps dashboard](https://reconops-demo.afeezbolajiola.workers.dev/) on Cloudflare Workers. The public demo is a fixed, read-only snapshot of **fictional** trades and tickets. It is not connected to any financial institution, identity provider, or real employee data. The authenticated onboarding and workflow portal runs locally.

![ReconOps hosted dashboard homepage](docs/screenshots/homepage.jpg)

Select an exception to open its dedicated ServiceNow-inspired record view: record information, SLA and assignment, fund/custodian/broker evidence, proposed resolution and timestamped activity. [Open a sample ticket](https://reconops-demo.afeezbolajiola.workers.dev/#ticket/REC-555BA4EB9D6FC192).

![ReconOps hosted ticket record](docs/screenshots/ticket-record.jpg)

The ticket workflow displays completed, waiting, and not-started stages, separate from immutable activity history. The public demo supports local proof-image previews without server upload. The authenticated local portal persists evidence with role checks and an audit event.

- [Daily operational report](https://reconops-demo.afeezbolajiola.workers.dev/#reports): current synthetic SLA listing, backlog, approval queue, and CSV export. Real local report access is supervisor-only.
- [Knowledge book](https://reconops-demo.afeezbolajiola.workers.dev/#knowledge): searchable training playbooks, unresolved investigation cases, and a distinct successful closure example. In the local portal, scoped ticket histories generate case guidance automatically; unresolved cases are never labeled as validated solutions.
- [Agent-assisted routing sandbox](https://reconops-demo.afeezbolajiola.workers.dev/#agents): replay alternative diagnoses, 5-minute reminders, supervisor escalation with analyst CC, approved mock messages and captured fictional email proof. The analyst must advance the ticket manually.


- [Operations intelligence](https://reconops-demo.afeezbolajiola.workers.dev/#intelligence): correlated parent incidents, alternative causes, dependency-aware workload triage, conflicting correspondence, verified-case retrieval, independent validation and preventive controls. Separate synthetic cohort; no autonomous financial action.

![Hosted operations intelligence workspace](docs/screenshots/intelligence.jpg)

## Quick start (v0.9)
Python 3.10+; no external dependencies.

```bash
python -m unittest -v
python portal.py
```

Open http://127.0.0.1:8000 and use the fictional HR roster in [demo walkthrough](docs/DEMO.md). Verification codes appear only in the local operator outbox; the portal provisions a fictional corporate login alias and assigns the trusted directory role. No real mailboxes, real identity accounts or live external actions are created.

- [Design decisions and tradeoffs](docs/DESIGN_DECISIONS.md)
- [Architecture and security boundaries](docs/ARCHITECTURE.md)
- [Agent-assisted workflow and approval rules](docs/AGENT_WORKFLOW.md)
- [Operations intelligence workflow and control boundaries](docs/INTELLIGENCE_WORKFLOW.md)
- [Private live-model and paper-broker lab](docs/LIVE_LAB.md) (private operator access; live LLM and Alpaca paper connectivity verified)
- [Demo walkthrough](docs/DEMO.md)
- Offline dashboard: `python dashboard.py`, then open Operations_Dashboard.html
- CLI engine: `python reconcile.py`

## Implementation history

### v0.1: First reconciliation prototype

Educational, synthetic data only. No live trades, external system access, or source-record modifications. Python 3.10+ and standard-library SQLite; no packages to install.

## Run
```sh
python reconcile.py
python -m unittest -v
```
For a saved report: `python reconcile.py --out results.json`. Use a new output filename.

## Analyst decisions so far
- Compare trade IDs within a single account and as-of snapshot.
- Compare quantity and economic attributes. Report rows missing in either direction.
- Search unmatched rows for a shared broker execution reference and corroborating economic attributes and execution time. A unique candidate is still an exception for review; ambiguous candidates are not silently joined.
- Investigate discrepancies against broker evidence before proposing a correction. For this prototype, a unique broker record must agree on every identity attribute and one side's quantity.
- Report proposals only. Neither data source is altered.

## First review exercise
The demo fund and custodian have a shared matching trade 101, a quantity break 102, two trades absent from opposite sources, and a candidate ID mapping (fund 105 vs custodian C905). Inspect the source CSVs and report. Can you independently explain why each row was classified?

## Limits and next design decisions
This is deliberately small: a pre-aligned, same-as-of snapshot of one execution per row, positive quantity and price, exact normalized timestamp/reference matching. It is not production-ready or accounting software. Real data needs source lineage, snapshot timing, instrument identifiers, corporate actions, lifecycle status (including cancellation, partial fills and allocations), fees, materiality, tolerances, exception assignment, approvals and audit history. Duplicate trade keys stop the run; there is no exception workflow or persistent audit trail yet. The code only proposes a correction, not an external broker confirmation or actual approved write.

## v0.2: Exception tickets and simulated approvals
Run `python ticketing.py` to see the ticket queue and the 200/180/190-share conflict example. The report uses a fictional USD→EUR rate of 0.90, a fictional settlement cutoff, and agreed illustrative thresholds. Below €1,000 is low (24h), from €1,000 to below €100,000 medium (4h), €100,000+ high (1h). Less than or equal to one hour to settlement is high, up to four hours is medium; the higher risk trigger wins. The deadline is capped by the settlement cutoff. Unknown exposure escalates for review. Notional is an indicative exposure, not a measured loss. The module creates a draft verification request, records fictional confirmations and proposals, and demonstrates independent approval with a timestamped history. The custodian correction is marked as an external request, not a write. No ticket is actually sent, no data is corrected, and actor strings are not real authentication. The JSON history is not yet a persistent, tamper-resistant audit log. Non-quantity corrections remain manual. Next steps: persistence, duplicate-ticket prevention across runs, authorized roles, workflow for closure/reconciliation rerun, scheduled SLA monitoring and user interface.

## v0.3: Persistent repeat-run and closure controls
Run `python ticket_store.py` for a synthetic SQLite demonstration. It creates a ticket, retries the same observation, detects it the next day without resetting its deadline, observes an explicitly matching record, and records two analyst confirmations before closure. A partial unique database index enforces one active ticket per account, fund/custodian trade IDs and exception category. A transactional run/issue observation key prevents duplicate updates; concurrent calls are tested. SLA deadline cannot be extended automatically. Reappearance before closure clears previous closure confirmations and invalidates obsolete evidence. After closure, a later recurrence creates a new episode. A missing row is not evidence of resolution. This module is a local store and closure demonstration; v0.2 investigation/approval is still a separate simulated workflow, not fully integrated with persistence, and roles are not authenticated. Complex ID mapping closures, changing exception classifications, real cutoff calendars, market rates, access control, and production-grade event retention require future design.

## v0.4: Integrated demo queue and dashboard
`python dashboard.py` creates a standalone read-only HTML report from a temporary SQLite demo, as of a fictional snapshot. Open Operations_Dashboard.html in a browser to filter by SLA risk, awaiting approval, stale, priority, or trade/ticket and inspect evidence/history. The v0.2 verification and correction proposal workflow is now persisted with `TicketStore.analyst_action`. Inactivity is 25% of the effective SLA (shortened by settlement cutoff), measured since last analyst action or creation; automated reobservations do not reset it. Known exposure sums indicative exception notionals, with unknown count separate; do not treat it as definitive financial loss (or assume exceptions cannot overlap). The dashboard is a static report, not a live operational service, and user roles are simulated. No live emails, approvals, orders or source changes occur.

## v0.5: Authenticated-role simulation and append-only event table
The local AccessService uses salted PBKDF2 password hashes and expiring in-memory opaque sessions. An offline provisioning routine supplies roles and account scope. The service derives actor identity from the session, checks scope and role before each protected read/action, and blocks an analyst from approving corrections. Fund analysts may create and investigate assigned/queued tickets; supervisors can approve; fund/custodian analysts confirm their respective sides; auditors can read. The SQLite event table rejects UPDATE and DELETE through triggers. Tests use fictional passwords and demonstrate blocked impersonation, cross-account reads, analyst approval and history edits/deletion. These are service-boundary learning exercises, not a deployed login portal. The static demo HTML is still a non-sensitive snapshot, not authenticated. Direct database and internal Python methods must be inaccessible to ordinary app users in a real deployment; SQLite triggers can be removed by a privileged database administrator. Production requires external identity (e.g. managed Entra ID), session security, rate limits, secure role provisioning, authenticated service/API boundaries, and separate immutable audit retention. Do not use real credentials or client data in this prototype.

## v0.6: Employee onboarding and local portal
Preapproved synthetic HR roster (employee ID, exact names and known contact, role and account). Contact verification uses random, expiring, limited-attempt codes in a private local simulated mail outbox. The user chooses a password, receives a unique fictional corporate email/login alias, then signs in with their directory-assigned role and account. The frontend and backend are connected to the existing SQLite ticket workflow; supervisor approvals are recorded with authenticated identity. Role changes are not self-service. This is a local HTTP server bound to 127.0.0.1, not a production deployment or real mailbox creation. 73 automated tests, including real local HTTP activation, approval and proof attachment flows. Public dashboard, ticket timeline, proof preview, report CSV download and knowledge search verified through the deployed browser.

## v0.7: Agent routing sandbox
Three deterministic task agents demonstrate evidence-based alternate diagnoses, exact-message approval, five-minute reminders, supervisor escalation with analyst CC, mock correspondence and verified fixture proof. The public demo is a recorded simulation and the local portal is not connected to a live agent runtime. No real email, external approval, or financial write is performed. Core tests remain dependency-free; optional Pillow renders illustrative receipt PNGs. See [agent workflow](docs/AGENT_WORKFLOW.md).

## v0.8: Evidence-led operations intelligence
The owner designed a six-capability workflow: correlate time-clustered breaks into a proposed parent without changing child deadlines; investigate causal alternatives rather than assume a system update caused the incident; prioritize long external dependencies before ready short tasks; reconcile contradictory email/report evidence and draft clarifications; retrieve comparable verified cases and independently validate proposed quantities; categorize recurring breaks and normalize rates by transaction volume to guide prevention. The linked synthetic demo and deterministic functions demonstrate the controls, not a connected LLM, real mail or trained predictive model. See [process and decisions](docs/INTELLIGENCE_WORKFLOW.md).

## v0.9: Live model and financial API adapter
Cloudflare Workers AI inference was successfully verified against fictional evidence using a JSON schema; the [separate private operator lab](https://reconops-live.afeezbolajiola.workers.dev/) now runs real model inference with an evidence-citation check and independent deterministic quantity veto (build 0.9.4). A fixed-origin, GET-only Alpaca paper adapter is implemented for orders, fills and positions, with nine additional automated contract tests. The Alpaca paper connection was verified on 22 Dec 2026: all three read-only endpoints returned successfully (zero orders, fills and positions in the account at verification). No orders were placed. Non-empty paper records have not yet been observed; contract tests exercise representative records. The public portfolio remains synthetic. See [setup, security boundaries and test status](docs/LIVE_LAB.md).
