"""Read-only, evidence-led intelligence tasks for the synthetic ReconOps demo.

Rules and statistics stand in for model inference. No model/API credentials,
external messages, source mutations or autonomous ticket status changes.
"""
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from hashlib import sha256
from statistics import median
import json
import re

def correlate(rows, window_minutes=10, minimum=5):
    """Fixed windows anchored at first detection; no chaining across windows.
    Distinct scoped tickets only; grouping is a candidate, not confirmed cause.
    """
    if window_minutes <= 0 or minimum < 2:
        raise ValueError("Invalid grouping policy")
    groups=defaultdict(list); seen=set()
    for r in sorted(rows,key=lambda x:(x["detected"],x["ticket_id"])):
        if r["ticket_id"] in seen or r.get("status")=="CLOSED": continue
        seen.add(r["ticket_id"])
        groups[(r["account"],r["custodian"],r["category"])].append(r)
    result=[]
    for (account,custodian,category),items in sorted(groups.items()):
        bucket=[]
        def emit(bucket):
            if len(bucket)<minimum:return
            ids=[r["ticket_id"] for r in bucket]
            # Deduplicate notional by execution within the same scoped group.
            exposures={}
            unknown=set()
            for r in bucket:
                key=r.get("execution") or r["ticket_id"]
                if r.get("exposure_eur") is None:unknown.add(key)
                else:exposures[key]=max(exposures.get(key,Decimal(0)),Decimal(str(r["exposure_eur"])))
            result.append({"parent_id":"PRB-"+sha256(("|".join(sorted(ids))).encode()).hexdigest()[:10].upper(),
              "account":account,"custodian":custodian,"category":category,"status":"SUSPECTED_COMMON_CAUSE",
              "first":bucket[0]["detected"],"last":bucket[-1]["detected"],"children":ids,
              "indicative_exposure_eur":str(sum(exposures.values(),Decimal(0))),"unknown_executions":len(unknown),
              "earliest_deadline":min(r["deadline"] for r in bucket),
              "child_deadlines":{r["ticket_id"]:r["deadline"] for r in bucket}})
        for r in items:
            if bucket and datetime.fromisoformat(r["detected"])-datetime.fromisoformat(bucket[0]["detected"])>timedelta(minutes=window_minutes):
                emit(bucket);bucket=[]
            bucket.append(r)
        emit(bucket)
    return result

def investigate_release(parent, evidence):
    """Temporal association does not establish cause. Return tests, not rollback."""
    return {"parent_id":parent["parent_id"],"alternatives":[
      {"cause":"Custodian release introduced transformation error","for":evidence["release"],"against":evidence["unaffected"],"next":"Compare before/after field mappings and processing logs; reproduce with controlled input."},
      {"cause":"Partial execution or settlement delay","for":evidence["settlement"],"against":evidence["broker"],"next":"Compare broker execution status and settlement timestamps for affected and unaffected trades."},
      {"cause":"Fund-side ingestion or extract timing","for":evidence["extract"],"against":"Custodian release timing is not proof of fund-side failure.","next":"Compare raw source files with ingestion audit logs and extract cutoff."}],
      "conclusion":"UNCONFIRMED","recommendation":"Investigate before any rollback; require independent evidence and human change approval."}

def triage(tasks):
    """Use empirical historic durations; no calibrated ML probability claim."""
    out=[]
    for t in tasks:
        history=t["history_minutes"]
        if t["remaining_minutes"]<0 or any(x<0 for x in history):raise ValueError("Negative duration")
        expected=median(history) if history else None
        fraction=sum(x>t["remaining_minutes"] for x in history)/len(history) if history else None
        out.append({**t,"median_minutes":expected,"historical_breach_fraction":fraction,
            "sample_count":len(history),"slack_minutes":t["remaining_minutes"]-expected if expected is not None else None,
            "action":"Prepare external request for exact-message approval; then work on ready tickets" if t["external"] else "Resolve ready task"})
    # Launch at-risk external dependencies first; unknown durations get review, not false assurance.
    return sorted(out,key=lambda t:(not (t["external"] and (t["slack_minutes"] is None or t["slack_minutes"]<=0)),
         t["slack_minutes"] if t["slack_minutes"] is not None else -float("inf"),-Decimal(str(t["exposure_eur"]))))

def extract_quantity(doc, account, execution):
    """Constrained text fixture parser: require exact account/reference and one value.
    Not a general-purpose email, attachment, or OCR model.
    """
    def field(name):
        return re.findall(r"^"+re.escape(name)+r":\s*([^\r\n]+)$",doc["text"],re.M)
    if field("Account")!=[account] or field("Execution")!=[execution]:return None
    vals=field("Quantity")
    if len(vals)!=1 or not re.fullmatch(r"[0-9]+(?:\.[0-9]+)?",vals[0]):return None
    return Decimal(vals[0])

def compare_correspondence(documents, account, execution):
    if len({d["id"] for d in documents})!=len(documents):raise ValueError("Duplicate evidence ID")
    values=[{"source_id":d["id"],"kind":d["kind"],"quantity":str(q) if (q:=extract_quantity(d,account,execution)) is not None else None,
             "sha256":sha256(d["text"].encode()).hexdigest()} for d in documents]
    valid=[Decimal(v["quantity"]) for v in values if v["quantity"] is not None]
    status="MISSING_OR_AMBIGUOUS" if len(valid)!=len(values) or len(valid)<2 else "CONFLICT" if len(set(valid))>1 else "CONSISTENT"
    return {"status":status,"evidence":values,"account":account,"execution":execution,
       "draft":("Please clarify the conflicting quantities for "+execution+" ("+ "; ".join(v["source_id"]+": "+str(v["quantity"]) for v in values)+"). Please provide a verified settlement record.") if status=="CONFLICT" else None,
       "approval":"Exact recipient and message approval required before communication; no automatic ticket advancement."}

def retrieve_cases(current,cases):
    """Retrieve only verified, scoped cases; compare relevant circumstances."""
    fields=("category","custodian","instrument","cause","settlement_state")
    candidates=[]
    for c in cases:
        if c["account"]!=current["account"] or c["status"]!="VERIFIED_CLOSED_CASE":continue
        same=[k for k in fields if current.get(k) is not None and current[k]==c.get(k)]
        different=[k for k in fields if current.get(k)!=c.get(k) or current.get(k) is None]
        if "category" not in same:continue
        candidates.append({"case_id":c["case_id"],"similarities":same,"differences_or_unknown":different,
             "score":len(same),"suggested_procedure":c["procedure"],"decision":"REVIEW_ONLY"})
    return sorted(candidates,key=lambda x:(-x["score"],x["case_id"]))

def validate_proposal(proposal, documents, account, execution):
    """Independent deterministic checker pulls original scoped broker and custodian records,
    not the investigation's extracted quantity. Any absence/conflict blocks correction.
    """
    scoped=[d for d in documents if d["kind"] in {"broker","custodian_report","custodian_email"}]
    quantities=[(d["id"],d["kind"],extract_quantity(d,account,execution)) for d in scoped]
    reasons=[]
    if not any(k=="broker" and q is not None for _,k,q in quantities):reasons.append("Verified broker execution is missing.")
    if not any(k.startswith("custodian") and q is not None for _,k,q in quantities):reasons.append("Custodian confirmation is missing.")
    if any(q is None for _,_,q in quantities):reasons.append("At least one evidence reference or quantity is ambiguous.")
    if len({q for _,_,q in quantities if q is not None})>1:reasons.append("Independent source quantities disagree.")
    proposed=Decimal(str(proposal))
    if any(q is not None and q!=proposed for _,_,q in quantities):reasons.append("Proposed quantity does not match all relevant source quantities.")
    return {"proposed_quantity":str(proposed),"state":"BLOCKED" if reasons else "READY_FOR_HUMAN_REVIEW",
        "reasons":reasons,"independent_evidence":[{"id":i,"kind":k,"quantity":str(q) if q is not None else None} for i,k,q in quantities],
        "human_gate":"No record correction until analyst and supervisor review and existing verification/closure controls."}

def prevention(periods):
    total=sum(p["breaks"] for p in periods)
    out=[]
    for p in periods:
        if p["breaks"]<0 or p["transactions"]<p["breaks"]:raise ValueError("Invalid break counts")
        rate=p["breaks"]/p["transactions"] if p["transactions"] else None
        previous=p.get("previous")
        prior=previous["breaks"]/previous["transactions"] if previous and previous["transactions"] else None
        out.append({**p,"share_of_breaks":p["breaks"]/total if total else None,
          "break_rate":rate,"previous_rate":prior,"rate_change_pp":100*(rate-prior) if rate is not None and prior is not None else None,
          "category":"RECURRING_CUSTODIAN_BREAKS","recommendation":"Investigate category-level recurrence and verified root causes; propose pre/post-release sample reconciliation and exception alerting. Compare matched-period break rates after approved controls."})
    return sorted(out,key=lambda p:-p["breaks"])

def demo_intelligence():
    start=datetime(2026,12,22,10,tzinfo=timezone.utc)
    rows=[{"ticket_id":f"SIM-{i+1:03d}","execution":f"EX-{i+1:03d}","account":"TRAINING-A","custodian":"Custodian A",
       "category":"QUANTITY_MISMATCH","detected":(start+timedelta(seconds=i*10)).isoformat(),
       "deadline":(start+timedelta(minutes=30,seconds=i*10)).isoformat(),"status":"OPEN","exposure_eur":"10000"} for i in range(50)]
    groups=correlate(rows)
    evidence={"release":"Release logged at 09:59; 50 quantity breaks appeared within nine minutes.",
       "unaffected":"Other trades processed after the release still match; a controlled comparison is needed.",
       "settlement":"Partial execution is plausible for individual trades.","broker":"Original execution facts still require corroboration across the group.",
       "extract":"One extract timestamp differs from the fund ingest timestamp."}
    tasks=triage([{"ticket_id":"SIM-001","remaining_minutes":30,"external":True,"history_minutes":[35,40,45,50,55],"exposure_eur":"10000"},
      {"ticket_id":"SIM-051","remaining_minutes":30,"external":False,"history_minutes":[3,4,5,6,7],"exposure_eur":"1000"}])
    def doc(id,kind,q):return {"id":id,"kind":kind,"text":f"Simulated source\nAccount: TRAINING-A\nExecution: EX-001\nQuantity: {q}"}
    documents=[doc("BROKER-001","broker",190),doc("EMAIL-001","custodian_email",180),doc("REPORT-001","custodian_report",190)]
    case={"account":"TRAINING-A","category":"QUANTITY_MISMATCH","custodian":"Custodian A","instrument":"Equity","cause":None,"settlement_state":"Pending"}
    history=[{"case_id":"KB-001","status":"VERIFIED_CLOSED_CASE",**case,"cause":"Partial execution","settlement_state":"Settled","procedure":"Verify executed quantity and both confirmations, propose approved correction, then rerun reconciliation."},
      {"case_id":"KB-002","status":"INVESTIGATION_ONLY",**case,"procedure":"Unverified workaround"}]
    periods=prevention([{"custodian":"Custodian A","breaks":40,"transactions":4000,"previous":{"breaks":50,"transactions":4000}},
       {"custodian":"Custodian B","breaks":35,"transactions":1000,"previous":{"breaks":30,"transactions":1000}},
       {"custodian":"Custodian C","breaks":25,"transactions":2000}])
    return {"scenario":"Separate fictional incident cohort; not the four-ticket queue","parents":groups,"investigation":investigate_release(groups[0],evidence),
      "triage":tasks,"documents":documents,"correspondence":compare_correspondence(documents,"TRAINING-A","EX-001"),
      "knowledge":retrieve_cases(case,history),"validation":validate_proposal(180,documents,"TRAINING-A","EX-001"),
      "prevention":periods,"controls":"Advisory only. Individual child SLAs and histories remain intact. Human approvals remain mandatory."}

if __name__=="__main__":print(json.dumps(demo_intelligence(),indent=2))
