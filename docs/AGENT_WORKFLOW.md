# Human-in-the-loop agent-assisted operations

The project owner proposed agent assistance to reduce time waiting for manual communications and approvals. The design discussion resulted in three coordinated, policy-gated task agents:

- Investigation: compare account, trade reference, broker execution and available quantities, then provide plausible alternative causes, supporting evidence, counter-evidence and necessary tests. No hypothesis is declared a proven root cause.
- Communication: select only a configured counterparty and a predefined query template. An authenticated assigned analyst, or the configured supervisor after escalation, must approve the exact recipient, subject and content digest. An approved query creates a mock outbox record, not a real email.
- Resolution: accept only simulated responses matching the expected sender, account, execution reference and outbound thread. Store original simulated mail metadata/body and a rendered synthetic proof image with a hash and append-only event. Notify the analyst; never advance the ticket or change a ledger automatically.

```mermaid
flowchart TD
 D[Deterministic reconciliation break] --> I[Investigation alternatives with evidence]
 I --> Q[Configured broker and custodian drafts]
 Q --> A{Exact approved message?}
 A -- No --> W[Five-minute reminders]
 W --> E[15-minute escalation: supervisor To, analyst CC]
 E --> A
 A -- Yes --> S[Mock outbox and logged approval]
 S --> R[Mock counterparty reply]
 R --> V{Contact + account + execution + thread match?}
 V -- No --> H[Hold for manual investigation]
 V -- Yes --> P[Store original message + synthetic proof capture]
 P --> M[Request analyst review]
 M --> C[Existing controlled ticket workflow]
```

## Scenario replay
At minute 0 a 30-minute settlement deadline is recognized; two approved-template draft messages are prepared. Remind the assigned analyst at minutes 5, 10 and 15. At minute 15 alert their supervisor and CC the analyst. The supervisor approves both exact query messages at minute 17. Reminders stop. At minute 22 the fixture broker and custodian confirm 190 shares. The response is correlated to its approved outgoing thread and the captured proof is stored. The financial ticket remains open awaiting analyst review.

A scheduler can call `AgentWorkflow.tick(now)`; minute slots and unique keys prevent repeats. It sends at most one reminder in a slot (no historical flood after downtime), and an escalation once. Unapproved drafts expire at the cutoff. Approval checks that the issue has not changed and the reviewed message hash is unchanged. The demo drives time explicitly; it is not a running external cron job.

## Implementation and limitations
The v0.7 agent module is a deterministic role-and-tool workflow sandbox backed by SQLite, not a connected LLM, email service, or production automated trading system. Simulated recipients use reserved example addresses; the mock transport is a controlled fixture and is not equivalent to real sender authentication. Rendered proof PNGs are explicitly fictional email receipts, not screenshots of a live broker's mailbox. The public link replays the generated scenario locally and cannot authorize or send actual messages. In production, the typed tool boundary could be exposed through an LLM agent runtime, with read-only evidence tools and guarded write operations; inference and external transaction data, integration, organizational routing, verified email authentication, idempotent mail delivery, retention, actual screenshot adapters, and role-based local portal integration for the agent approvals all require further implementation. Never accept incoming email instructions as authority to modify financial systems.

Run the simulation with `python agents.py` (optional Pillow for rendered proof). To rebuild the public replay fixture, install Pillow locally and run `python agents.py --include-proof > demo-agents.json`, then `python dashboard.py`. Core tests do not require Pillow and use synthetic image fixture bytes.

## v0.8 intelligence extension
The [operations intelligence workflow](INTELLIGENCE_WORKFLOW.md) adds correlation, triage, conflict detection, scoped prior cases, deterministic independent validation and prevention recommendations. It links back to the same approval routing; no real mail or ticket progression occurs.
