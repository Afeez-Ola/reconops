"""Scoped operations reporting and reusable investigation guidance."""
import csv
import io
import json
from datetime import datetime,timezone
from decimal import Decimal
from dashboard import build_metrics
from ticketing import timestamp

PLAYBOOKS={
 "RECURRING_CUSTODIAN_BREAKS":{"title":"Recurring custodian breaks and problem management","steps":["Group scoped, distinct child tickets by custodian, category and bounded time window; keep child SLAs and histories.","Record candidate causes and counter-evidence; compare release logs, unaffected trades and original source evidence before confirming a cause.","Use total transaction volume to normalize break rates; compare like-for-like categories and periods.","Recommend preventive controls for supervisor review; track the normalized rate after implementation."]},
 "QUANTITY_MISMATCH":{"title":"Investigate a quantity mismatch","steps":["Verify account and trade/execution reference, timestamp, instrument and side.","Compare quantities and check partial executions, cancellations and amendments.","Retrieve broker execution evidence; obtain custodian confirmation.","Propose correction and obtain independent approval. Rerun reconciliation and obtain both closure confirmations."]},
 "MISSING_AT_FUND":{"title":"Custodian trade missing from the fund","steps":["Check trade and execution references across source systems.","Check reporting cutoff, cancellation and pending settlement status.","Ask the fund operations owner to investigate; obtain broker and custodian evidence.","Record the approved resolution and confirm the matched rerun."]},
 "MISSING_AT_CUSTODIAN":{"title":"Fund trade missing from the custodian","steps":["Verify trade identifiers and account scope.","Check settlement timing, failed or delayed records and broker execution evidence.","Prepare a custodian verification request; record their response.","Resolve, rerun and obtain dual confirmation."]},
 "ID_MAPPING_CANDIDATE":{"title":"Investigate mismatched internal trade IDs","steps":["Compare broker execution reference, account, instrument, side, quantity and time.","Reject ambiguous or multiple candidates; do not overwrite source IDs.","Obtain evidence and independent review of the proposed mapping.","Rerun to confirm the reconciled records."]},
 "ATTRIBUTES_MISMATCH":{"title":"Investigate economic attribute mismatch","steps":["Compare field values and timestamps with the original execution.","Check currency, price conventions, corporate action and settlement state.","Seek reliable evidence and route to an analyst for controlled resolution."]}
}

def knowledge_book(store,account=None,query=""):
    """Read-only cases linked to source tickets; unresolved cases are not solutions."""
    articles=[{"kind":"PLAYBOOK","status":"TRAINING_GUIDANCE","category":key,**value} for key,value in PLAYBOOKS.items()]
    for row in store.snapshot():
        p=json.loads(row["payload"]);issue=p["issue"]
        if account is not None and issue["account"]!=account:continue
        events=store.history(row["ticket_id"])
        closed=row["status"]=="CLOSED" and {"MATCH_OBSERVED","CONFIRMED_FUND","CONFIRMED_CUSTODIAN","CLOSED"}.issubset({e["kind"] for e in events})
        article={"kind":"CASE","status":"VERIFIED_CLOSED_CASE" if closed else "INVESTIGATION_ONLY","category":issue["status"],
                 "title":row["ticket_id"]+" · "+issue["status"].replace("_"," ").title(),"ticket_id":row["ticket_id"],
                 "summary":f'Fund {issue.get("fund_id") or "missing"} / custodian {issue.get("custodian_id") or "missing"}; status {row["status"].replace("_"," ").lower()}.',
                 "steps":[f'{e["kind"].replace("_"," ").title()} — {e["actor"]} — {e["at"]}' for e in events],
                 "resolution":("Closed after explicit matching data and dual analyst confirmations. Review source evidence before applying to another trade." if closed else "This case is not a validated resolution. Follow the relevant playbook and investigate independently.")}
        articles.append(article)
    q=query.strip().casefold()
    return [a for a in articles if not q or q in json.dumps(a).casefold()]

def daily_report(store,now,account=None):
    """Today (UTC), current scoped snapshot. This is not a reconstructed historical report."""
    now=timestamp(now);start=now.replace(hour=0,minute=0,second=0,microsecond=0)
    m=build_metrics(store,now,account=account)
    created=closed=0
    for row in store.snapshot():
        p=json.loads(row["payload"])
        if account is not None and p["issue"]["account"]!=account:continue
        created+=int(start<=datetime.fromisoformat(p["created_at"])<=now)
        closed+=int(row["status"]=="CLOSED" and p.get("closed_at") is not None and start<=datetime.fromisoformat(p["closed_at"])<=now)
    return {"period_start":start.isoformat(),"as_of":now.isoformat(),"created_today":created,"closed_today":closed,
            "active":m["active"],"overdue":m["overdue"],"at_risk":m["at_risk"],"approvals":m["approvals"],"stale":m["stale"],
            "known_exposure_eur":m["known_exposure_eur"],"unknown_exposure_count":m["unknown_exposure_count"],"rows":m["rows"]}

def report_csv(report):
    f=io.StringIO();w=csv.writer(f)
    w.writerow(["Daily UTC report",report["period_start"],report["as_of"]])
    for key in ["created_today","closed_today","active","overdue","at_risk","approvals","stale","known_exposure_eur","unknown_exposure_count"]:w.writerow([key,report[key]])
    w.writerow([])
    columns=["ticket_id","account","issue","status","priority","deadline","sla_minutes_left","sla_breached","sla_at_risk","stale","awaiting_approval","exposure_eur"]
    w.writerow(columns)
    def safe(v):
        if isinstance(v,str) and v[:1] in ("=","+","-","@","\t","\r"):return "'"+v
        return v
    for r in report["rows"]:w.writerow([safe(r.get(k,"")) for k in columns])
    return f.getvalue().encode("utf-8-sig")
