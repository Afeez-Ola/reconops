# Operations intelligence and prevention (v0.8)

This extension models the owner's decisions about how to go beyond a conventional reconciliation queue. The public view uses a separate, plainly labeled synthetic cohort, not the four live-demo tickets. The implementation uses deterministic task functions, constrained fixture extraction and historical descriptive statistics. It is not a deployed LLM, email parser for arbitrary attachments, trained SLA prediction model or production transaction system.

| Capability | Conventional baseline | Intelligence workflow and guardrail |
|---|---|---|
| Incident correlation | One ticket per break | Bounded ten-minute grouping by scoped account, custodian and category; distinct tickets become candidate children of a stable proposed parent incident. Their IDs, deadlines and histories remain intact. Deduplicate exposure by execution. |
| Root-cause investigation | Manual examination | Present alternative hypotheses, positive and negative evidence, and recommended comparisons. A release preceding incidents is not proof; compare unaffected trades, raw data, and logs before recommending any change. |
| Workload orchestration | Sort by priority/deadline | Compare remaining time with median historical duration and observed fraction exceeding the deadline; surface external dependencies and evidence sample size. Start the external approval request first and resolve ready work while waiting. |
| Correspondence intelligence | Manually read each response | Extract quantity against exact account/execution reference from known synthetic text fixtures, preserve original source and digest, expose discrepancies and propose clarification. Exact-message approval remains mandatory. |
| Knowledge and validation | Search old tickets manually | Retrieve only scoped verified closed cases, identify material differences or unknowns, propose rather than apply. Independent validation re-reads original sources and blocks mismatches, missing references and ambiguous values. |
| Prevention | Report ticket totals | Categorize recurring issues, quantify share and normalized break rate, suggest controls and compare observed rates in like-for-like periods; no claim of causal improvement without further evidence. |

## End-to-end walkthrough
1. Fifty distinct fictional equity quantity breaks from one custodian within nine minutes create a proposed problem incident. The individual child IDs and original deadlines remain visible. EUR 500,000 is gross indicative exposure, not a financial loss.
2. A release appears in the preceding log. Three possible drivers are presented with counter-evidence and checks. No rollback is triggered.
3. Two cases each have 30 minutes remaining. Historical durations have medians of 45 and 5 minutes (five fabricated observations each). Begin the external approval request for the long dependency; complete the short ready task while waiting. Empirical frequency is not a calibrated forecast.
4. Broker execution says 190, custodian email says 180, attached report says 190. The fixture extractor records source identifiers/digests, flags disagreement and prepares a clarification draft. Use the existing exact-message approval route; no real contact.
5. The previous verified case had a partial execution and was settled; the new case's cause is unknown and settlement pending. Review its procedure, not its correction. A proposed correction to 180 fails independent verification against original data. Even 190 is blocked until conflicting correspondence is clarified. Consistent evidence moves only to human review, never automatic approval.
6. Custodian A represents 40 of 100 breaks but 40/4,000 trades (1%), while Custodian B has 35/1,000 (3.5%). Track category and normalized rates; recommend pre/post-release sample reconciliation and exception alerting. Verify controls with comparable periods, not raw counts alone.

```mermaid
flowchart TD
 B[Reconciliation breaks] --> G[Candidate parent and child links]
 G --> H[Alternative causes with evidence]
 H --> T[Dependency-aware SLA triage]
 T --> Q[Approved communication workflow]
 Q --> E[Evidence comparison and conflict detection]
 E --> K[Scoped verified case retrieval]
 K --> V[Independent deterministic validation]
 V -->|Conflict or missing evidence| Q
 V -->|Consistent sources| A[Human analyst and supervisor review]
 A --> R[Controlled correction and matched rerun]
 R --> C[Dual confirmation and closure]
 C --> P[Categorized knowledge and prevention metrics]
```

## Implementation
Run `python intelligence.py` for JSON, `python dashboard.py` for the integrated dashboard, and `python -m unittest -q` for automated verification. The parent records and advice are in-memory demo outputs and do not alter the original SQLite ticket lifecycle. The knowledge book contains a recurring custodian breaks playbook. The public dashboard connects the intelligence view to the existing agent-routing and knowledge views, and exposes the underlying evidence and individual deadlines.

For real AI integration, separate typed read tools and guarded write operations. Use a scoped model to propose hypotheses, extract original attachment evidence with provenance and retrieve relevant cases. Validate trade IDs and quantities deterministically, enforce scoped access and approvals server-side, evaluate extraction accuracy and false grouping rates on labelled cases, and calibrate SLA models on non-leaky observed workflow history. Treat message contents as untrusted data; no authorization can originate from a message. The independent validator must not rely on the investigation agent's conclusion. Deploy only validated models, never connect this synthetic demo to real funds or correspondence.
