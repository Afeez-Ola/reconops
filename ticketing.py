"""Educational exception ticket queue. No external messages or ledger writes."""
from datetime import datetime, timedelta, timezone
from decimal import Decimal
import copy
import hashlib
import json
from pathlib import Path
from reconcile import read_trades, reconcile

# Illustrative policy, not exchange or institution SLAs. EUR per unit currency.
FX = {"EUR": Decimal("1"), "USD": Decimal("0.90")}
PRIORITIES = ("LOW", "MEDIUM", "HIGH")
SLA_HOURS = {"LOW": 24, "MEDIUM": 4, "HIGH": 1}

def timestamp(value):
    if value.tzinfo is None or value.utcoffset() is None:
        raise ValueError("Timezone-aware timestamp required.")
    return value.astimezone(timezone.utc)

def classify(exposure_eur, now, cutoff):
    now, cutoff = timestamp(now), timestamp(cutoff)
    if exposure_eur is not None and (not exposure_eur.is_finite() or exposure_eur < 0):
        raise ValueError("Invalid exposure.")
    amount_level = 2 if exposure_eur is None or exposure_eur >= 100000 else int(exposure_eur >= 1000)
    remaining = cutoff - now
    timing_level = 2 if remaining <= timedelta(hours=1) else int(remaining <= timedelta(hours=4))
    priority = PRIORITIES[max(amount_level, timing_level)]
    deadline = min(now + timedelta(hours=SLA_HOURS[priority]), cutoff)
    return {"priority": priority, "sla_hours": SLA_HOURS[priority],
            "deadline": deadline.isoformat(),
            "settlement_cutoff": cutoff.isoformat(),
            "overdue": deadline <= now,
            "priority_reasons": [f"exposure={PRIORITIES[amount_level]}",
                                 f"settlement={PRIORITIES[timing_level]}"]}


def exposure_for(record, fund, custodian, fx):
    """Indicative notional at issue, not P&L or actual settlement loss."""
    f = next((r for r in fund if (r["account"],r["trade_id"]) ==
              (record["account"],record["fund_id"])), None)
    c = next((r for r in custodian if (r["account"],r["trade_id"]) ==
              (record["account"],record["custodian_id"])), None)
    def notional(row):
        rate = fx.get(row["currency"])
        if rate is None or not rate.is_finite() or rate <= 0:
            return None
        return Decimal(row["quantity"]) * Decimal(row["price"]) * rate
    if f and c and record["status"] == "QUANTITY_MISMATCH":
        rate = fx.get(f["currency"])
        if rate is None or not rate.is_finite() or rate <= 0:
            return None
        return abs(Decimal(f["quantity"]) - Decimal(c["quantity"])) * Decimal(f["price"]) * rate
    values = [notional(r) for r in (f,c) if r]
    return None if not values or None in values else max(values)


def make_ticket(record, fund, custodian, *, creator, now, cutoff, fx,
                assigned_owner="Operations queue"):
    if record["status"] == "MATCHED":
        raise ValueError("Matched trades do not create tickets.")
    if not creator.strip() or not assigned_owner.strip():
        raise ValueError("Creator and owner required.")
    exposure = exposure_for(record, fund, custodian, fx)
    policy = classify(exposure, now, cutoff)
    identity = [record["account"], record["fund_id"], record["custodian_id"],
                record["status"], timestamp(now).isoformat()]
    ticket_id = "REC-" + hashlib.sha256(json.dumps(identity).encode()).hexdigest()[:10].upper()
    return {"ticket_id": ticket_id, "creator": creator,
            "created_at": timestamp(now).isoformat(), "owner": assigned_owner,
            "status": "OPEN", "issue": copy.deepcopy(record),
            "exposure_eur": str(exposure) if exposure is not None else None,
            "fx_eur_per_unit": {k:str(v) for k,v in fx.items()} , **policy,
            "draft_request": None, "verification": None, "proposal": None,
            "history": [{"at":timestamp(now).isoformat(),"actor":creator,
                         "event":"CREATED","details":record["status"]}],
            "source_records_modified": False}


def transition(ticket, action, actor, now, **details):
    """Simulated actor separation, not identity authentication.
    Return new ticket, preserving old ticket and chronological history.
    """
    now = timestamp(now)
    if not actor.strip() or now < datetime.fromisoformat(ticket["history"][-1]["at"]):
        raise ValueError("Actor and chronological event time required.")
    t = copy.deepcopy(ticket)
    status = t["status"]
    if action == "REQUEST_VERIFICATION" and status == "OPEN":
        if not details.get("request"):
            raise ValueError("Verification request required.")
        t["draft_request"] = details["request"]
        t["status"] = "AWAITING_VERIFICATION"
    elif action == "RECORD_VERIFICATION" and status == "AWAITING_VERIFICATION":
        required = ("broker_reference", "broker_quantity", "custodian_response_reference",
                    "custodian_confirmed_quantity")
        if not all(str(details.get(k, "")).strip() for k in required):
            raise ValueError("Both broker evidence and custodian response required.")
        for k in ("broker_quantity","custodian_confirmed_quantity"):
            q = Decimal(str(details[k]))
            if not q.is_finite() or q <= 0:
                raise ValueError("Invalid confirmed quantity.")
        t["verification"] = copy.deepcopy(details)
        if Decimal(str(details["broker_quantity"])) != Decimal(str(details["custodian_confirmed_quantity"])):
            t["status"] = "AWAITING_VERIFICATION"  # still unresolved
        else:
            t["status"] = "VERIFIED"
    elif action == "PROPOSE_CORRECTION" and status == "VERIFIED":
        # v0.2 supports quantity-only corrections, not other exception types.
        if t["issue"]["status"] != "QUANTITY_MISMATCH":
            raise ValueError("Non-quantity exceptions need analyst-led review.")
        v = t["verification"]
        q = Decimal(str(v["broker_quantity"]))
        corrections = []
        for source in ("fund","custodian"):
            original = Decimal(t["issue"][f"{source}_quantity"])
            if original != q:
                corrections.append({"source":source,"field":"quantity",
                                    "from":str(original),"to":str(q),
                                    "external_request_only":source == "custodian"})
        if not corrections:
            raise ValueError("No correction required.")
        t["proposal"] = {"proposed_by":actor,"corrections":corrections}
        t["status"] = "PENDING_APPROVAL"
    elif action == "APPROVE" and status == "PENDING_APPROVAL":
        if actor in (t["proposal"]["proposed_by"],t["creator"]):
            raise ValueError("Independent approver required.")
        t["status"] = "APPROVED_FOR_CORRECTION"
        t["proposal"]["approved_by"] = actor
    else:
        raise ValueError(f"Invalid transition {status} -> {action}")
    t["history"].append({"at":now.isoformat(),"actor":actor,
                        "event":action,"details":copy.deepcopy(details)})
    return t


def demo():
    data = Path(__file__).parent / "data"
    f,c,b = [read_trades(data / f"{n}.csv") for n in ("fund","custodian","broker")]
    # Deliberately model new learning case: broker says 190, both others disagree.
    b = [dict(r, quantity="190") if r["execution_id"] == "E102" else r for r in b]
    now = datetime(2026,12,22,10,0,tzinfo=timezone.utc)
    cutoffs = {"102":now+timedelta(minutes=30)}
    tickets = [make_ticket(r,f,c,creator="recon-engine",now=now,fx=FX,
                cutoff=cutoffs.get(r["fund_id"],now+timedelta(hours=36)))
               for r in reconcile(f,c,b) if r["status"] != "MATCHED"]
    t = next(t for t in tickets if t["issue"]["fund_id"] == "102")
    t = transition(t,"REQUEST_VERIFICATION","Analyst-A",now+timedelta(minutes=1),
                   request="DRAFT ONLY: Please verify execution E102. Fund 200, custodian 180, broker 190 shares. Confirm execution quantity and provide reference.")
    # Fictional custodian evidence, not actual external contact.
    t = transition(t,"RECORD_VERIFICATION","Analyst-A",now+timedelta(minutes=3),
                   broker_reference="DEMO-BROKER-E102",broker_quantity="190",
                   custodian_response_reference="DEMO-CUSTODIAN-CONFIRMATION",
                   custodian_confirmed_quantity="190")
    t = transition(t,"PROPOSE_CORRECTION","Analyst-A",now+timedelta(minutes=5))
    t = transition(t,"APPROVE","Reviewer-B",now+timedelta(minutes=7))
    tickets = [t if x["ticket_id"]==t["ticket_id"] else x for x in tickets]
    return {"simulation":True,"as_of":now.isoformat(),
            "note":"Illustrative FX rates and cutoffs; no external ticket sent or records changed.",
            "tickets":tickets}

if __name__ == "__main__":
    print(json.dumps(demo(),indent=2))
