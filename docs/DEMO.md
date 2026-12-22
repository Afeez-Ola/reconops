# Run the portfolio demo locally

Requirements: Python 3.10+ and a browser. No third-party dependencies.

```bash
python -m unittest -v
python portal.py
```

Open http://127.0.0.1:8000. Click **Activate your preapproved employee account**. Use one of these fictional directory entries:

| Employee ID | First | Last | Contact email | Assigned role |
|---|---|---|---|---|
| EMP-001 | Ava | Morgan | ava.morgan@example.test | Fund analyst |
| EMP-002 | Noah | Reed | noah.reed@example.test | Supervisor |
| EMP-003 | Mira | Patel | mira.patel@example.test | Custodian analyst |
| EMP-004 | Leo | Taylor | leo.taylor@example.test | Auditor |
| EMP-005 | Ava | Morgan | ava.morgan2@example.test | Fund analyst, separate F002 account |

From the local operator terminal, read the newest verification JSON under the private `instance/outbox/` directory, then enter its code and choose a password **only for this demo**. No real email is sent. The corporate username appears after activation (e.g. ava.morgan@recon.example). Sign in with that assigned name and the chosen password. No role selection.

Try the seeded quantity mismatch pending approval. Sign in as an analyst; the approval action is unavailable. Activate the supervisor and approve after reviewing its evidence. Return to the ticket history. The approval is recorded with the authenticated actor and the issue moves to approved-for-correction, but no ledger write occurs. Sign in as the F002 employee: the F001 queue is not exposed.

Use a separate instance directory to reset the demo without deleting existing data: `python portal.py --instance instance-demo2 --port 8001`.

Read-only offline dashboard:
```bash
python dashboard.py
```
Open Operations_Dashboard.html. Filter on SLA, pending approval, stale tickets and priority; click an exception for evidence.

No mailbox, LinkedIn post, custodian ticket or live financial record is created by this demo.

## Public hosted workspace

[View the read-only dashboard](https://reconops-demo.afeezbolajiola.workers.dev/). It is a synthetic snapshot hosted on Cloudflare Workers. The exception queue has a ServiceNow-inspired dedicated ticket record showing structured fields, the evidence comparison, verified/proposed quantities and activity timeline. Select a ticket identifier; use the back button to return. No live identity, mailboxes, or write operations are exposed.

### Additional workflow capabilities
Click a ticket to view its record and timeline, including waiting and not-started steps. In the public demo, proof images are local previews only; in the authenticated portal, an authorized analyst can attach bounded PNG/JPEG/WebP images that persist locally with an audit event. Use only fictional proof. A supervisor sees **Generate daily report** and downloads a scoped current-day CSV. All authorized account users can search the Knowledge book for reusable playbooks and case history. Unresolved cases are explicitly investigation only.

## Agent routing replay
[Open the agent-assisted scenario](https://reconops-demo.afeezbolajiola.workers.dev/#agents). Start at minute zero, advance five minutes at a time, inspect the supervisor escalation at minute 15 and the mock email evidence at minute 22. The ticket stays open. This is a fixed synthetic scenario, not connected to an actual custodian, broker or email service. Core tests cover the agent policy; optional Pillow generates the simulated email receipt graphics.

## Operations intelligence scenario
Run `python intelligence.py` and `python dashboard.py`, then open Operations_Dashboard.html and select Operations intelligence. See the 50-child incident, inspect original deadlines and competing hypotheses, compare 45- and 5-minute tasks, expand conflicting source documents, review the rejected correction and compare normalized custodian rates. This scenario is separate fictional data. [Full walkthrough](INTELLIGENCE_WORKFLOW.md).
