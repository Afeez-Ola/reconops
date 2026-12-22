"""Generate a read-only, portable HTML dashboard from a simulated SQLite queue."""
from datetime import datetime,timedelta,timezone
from decimal import Decimal
import argparse
import json
from pathlib import Path
import tempfile
from reconcile import read_trades,reconcile
from ticketing import make_ticket,FX,timestamp
from ticket_store import TicketStore

ANALYST_EVENTS={"REQUEST_VERIFICATION","RECORD_VERIFICATION","PROPOSE_CORRECTION","PROOF_ATTACHED",
                "APPROVE","CONFIRMED_FUND","CONFIRMED_CUSTODIAN"}

def workflow_steps(status, events):
    """Planned process state plus actual timestamps; do not mark unrecorded actions done."""
    events_by_kind={e["kind"]:e for e in events}
    steps=[
      ("Exception detected","CREATED","Reconciliation engine"),
      ("Verification request prepared","REQUEST_VERIFICATION","Assigned analyst"),
      ("Broker and custodian verified","RECORD_VERIFICATION","Assigned analyst"),
      ("Resolution proposed","PROPOSE_CORRECTION","Assigned analyst"),
      ("Supervisor approval","APPROVE","Independent supervisor"),
      ("Corrected records reconcile","MATCH_OBSERVED","Operations / reconciliation"),
      ("Fund confirmation","CONFIRMED_FUND","Fund analyst"),
      ("Custodian confirmation","CONFIRMED_CUSTODIAN","Custodian analyst"),
      ("Ticket closed","CLOSED","Reconciliation engine")]
    waiting={"OPEN":1,"AWAITING_VERIFICATION":2,"VERIFIED":3,
             "PENDING_APPROVAL":4,"APPROVED_FOR_CORRECTION":5,
             "PENDING_CLOSURE":6}.get(status)
    if status=="PENDING_CLOSURE" and "CONFIRMED_FUND" in events_by_kind: waiting=7
    if status=="PENDING_CLOSURE" and "CONFIRMED_CUSTODIAN" in events_by_kind: waiting=6
    result=[]
    for i,(name,kind,owner) in enumerate(steps):
        observed=events_by_kind.get(kind)
        valid=observed and (status=="CLOSED" or (waiting is not None and i<waiting))
        state="COMPLETE" if valid else "WAITING" if i==waiting else "NOT_STARTED"
        # Either closure party may confirm first.
        if status=="PENDING_CLOSURE" and kind in ("CONFIRMED_FUND","CONFIRMED_CUSTODIAN") and observed:
            state="COMPLETE";valid=True
        result.append({"label":name,"state":state,"owner":observed["actor"] if valid else owner,
                        "at":observed["at"] if valid else None})
    return result

def build_metrics(store,now,inactivity_fraction=0.25,account=None):
    now=timestamp(now)
    if not 0<inactivity_fraction<=1:
        raise ValueError("Inactivity fraction must be in (0,1].")
    rows=[]
    for r in store.snapshot():
        p=json.loads(r["payload"])
        if r["status"]=="CLOSED" or (account is not None and p["issue"]["account"]!=account):
            continue
        created=datetime.fromisoformat(p["created_at"])
        deadline=datetime.fromisoformat(p["deadline"])
        if now<created:
            raise ValueError("Dashboard as-of predates ticket creation.")
        events=[e for e in store.history(r["ticket_id"])
                if datetime.fromisoformat(e["at"])<=now]
        if len(events)!=len(store.history(r["ticket_id"])):
            raise ValueError("Historical as-of replay not supported.")
        last=max([created]+[datetime.fromisoformat(e["at"]) for e in events if e["kind"] in ANALYST_EVENTS])
        remaining=(deadline-now).total_seconds()/60
        threshold=max(0,(deadline-created).total_seconds()/60)*inactivity_fraction
        age=(now-last).total_seconds()/60
        rows.append({"ticket_id":p["ticket_id"],"account":p["issue"]["account"],
            "fund_id":p["issue"]["fund_id"],"custodian_id":p["issue"]["custodian_id"],
            "issue":p["issue"]["status"],"priority":p["priority"],"status":r["status"],
            "owner":p["owner"],"exposure_eur":p["exposure_eur"],
            "deadline":p["deadline"],"settlement_cutoff":p["settlement_cutoff"],
            "sla_minutes_left":round(remaining,1),"sla_breached":remaining<=0,
            "sla_at_risk":0<remaining<=threshold,"last_analyst_activity":last.isoformat(),
            "inactive_minutes":round(age,1),"inactivity_limit_minutes":round(threshold,1),
            "stale":age>=threshold,"awaiting_approval":r["status"] in ("PENDING_APPROVAL","PENDING_CLOSURE"),
            "events":events,"issue_detail":p["issue"],"created_at":p["created_at"],
            "last_observed_at":p.get("last_observed_at",p["created_at"]),
            "verification":p.get("verification"),"proposal":p.get("proposal"),
            "workflow":workflow_steps(r["status"],events)})
    rows.sort(key=lambda r:r["sla_minutes_left"])
    total=sum((Decimal(r["exposure_eur"]) for r in rows if r["exposure_eur"] is not None),Decimal(0))
    return {"as_of":now.isoformat(),"inactivity_fraction":inactivity_fraction,
      "active":len(rows),"overdue":sum(r["sla_breached"] for r in rows),
      "at_risk":sum(r["sla_at_risk"] for r in rows),
      "approvals":sum(r["awaiting_approval"] for r in rows),
      "stale":sum(r["stale"] for r in rows),"known_exposure_eur":str(total),
      "unknown_exposure_count":sum(r["exposure_eur"] is None for r in rows),"rows":rows}

def demo_store(path,anchor=None):
    store=TicketStore(path)
    data=Path(__file__).parent/"data"
    f,c,b=[read_trades(data/f"{x}.csv") for x in ("fund","custodian","broker")]
    b=[dict(r,quantity="190") if r["execution_id"]=="E102" else r for r in b]
    t0=timestamp(anchor) if anchor else datetime(2026,12,22,10,tzinfo=timezone.utc)
    ids={}
    for r in reconcile(f,c,b):
        if r["status"]=="MATCHED":
            continue
        cutoff=t0+timedelta(minutes=30) if r["fund_id"]=="102" else t0+timedelta(hours=12)
        ticket=make_ticket(r,f,c,creator="recon-engine",now=t0,cutoff=cutoff,fx=FX)
        ids[r["fund_id"] or r["custodian_id"]]=store.observe_break(ticket,"run-001",t0)
    tid=ids["102"]
    store.analyst_action(tid,"REQUEST_VERIFICATION","Analyst-A",t0+timedelta(minutes=1),
        request="DRAFT: request custodian verification of broker execution E102.")
    store.analyst_action(tid,"RECORD_VERIFICATION","Analyst-A",t0+timedelta(minutes=4),
        broker_reference="DEMO-BROKER-E102",broker_quantity="190",
        custodian_response_reference="DEMO-CUSTODIAN-E102",custodian_confirmed_quantity="190")
    store.analyst_action(tid,"PROPOSE_CORRECTION","Analyst-A",t0+timedelta(minutes=6))
    # A different analyst has recently started investigating trade 103.
    store.analyst_action(ids["103"],"REQUEST_VERIFICATION","Analyst-C",t0+timedelta(hours=1,minutes=50),
        request="DRAFT: confirm whether E103 failed settlement or is missing from this extract.")
    return store,t0+timedelta(hours=2)

def render_html(metrics):
    template=Path(__file__).with_name("dashboard_template.html").read_text(encoding="utf-8")
    safe=json.dumps(metrics).replace("<","\\u003c").replace(">","\\u003e").replace("&","\\u0026")
    return template.replace("__DATA_JSON__",safe)

if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("--out",type=Path,default=Path(__file__).parent/"Operations_Dashboard.html")
    args=parser.parse_args()
    with tempfile.TemporaryDirectory() as d:
        store,now=demo_store(Path(d)/"dashboard.db")
        metrics=build_metrics(store,now)
        from knowledge import daily_report,knowledge_book
        metrics["report"]={k:v for k,v in daily_report(store,now).items() if k!="rows"}
        metrics["knowledge"]=knowledge_book(store)
        # Separate, explicitly fictional closed case for training.
        from ticket_store import demo as closed_case_demo
        path=Path(d)/"previous-case.db";closed_case_demo(path)
        closed_case_articles=[a for a in knowledge_book(TicketStore(path)) if a["status"]=="VERIFIED_CLOSED_CASE"]
        for a in closed_case_articles:
            a["title"]="Worked example: resolved quantity mismatch (separate fixture)"
            a.pop("ticket_id",None)
            a["summary"]="Independent synthetic closure scenario, not the current dashboard ticket; both parties confirmed the matched rerun."
        metrics["knowledge"]+=closed_case_articles
        from intelligence import demo_intelligence
        metrics["intelligence"]=demo_intelligence()
        agent_path=Path(__file__).with_name("demo-agents.json")
        if agent_path.exists():metrics["agents"]=json.loads(agent_path.read_text(encoding="utf-8"))
    args.out.write_text(render_html(metrics),encoding="utf-8")
    print(json.dumps({k:v for k,v in metrics.items() if k!="rows"},indent=2))
