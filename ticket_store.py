"""Local SQLite ticket persistence and repeat-run controls (training only)."""
import sqlite3
import json
import hashlib
from datetime import datetime, timedelta, timezone
from pathlib import Path
from ticketing import make_ticket, classify, timestamp, FX, PRIORITIES
from reconcile import reconcile, read_trades
from decimal import Decimal

SCHEMA = """
CREATE TABLE IF NOT EXISTS tickets(
  ticket_id TEXT PRIMARY KEY, issue_key TEXT NOT NULL,
  status TEXT NOT NULL, payload TEXT NOT NULL, last_seen TEXT NOT NULL,
  match_run TEXT, fund_confirmation TEXT, custodian_confirmation TEXT);
CREATE UNIQUE INDEX IF NOT EXISTS one_active_ticket
ON tickets(issue_key) WHERE status <> 'CLOSED';
CREATE TABLE IF NOT EXISTS observations(
  run_id TEXT NOT NULL, issue_key TEXT NOT NULL, digest TEXT NOT NULL,
  ticket_id TEXT NOT NULL REFERENCES tickets(ticket_id),
  PRIMARY KEY(run_id,issue_key));
CREATE TABLE IF NOT EXISTS proofs(
  proof_id TEXT PRIMARY KEY,ticket_id TEXT NOT NULL REFERENCES tickets(ticket_id),
  actor TEXT NOT NULL,uploaded_at TEXT NOT NULL,filename TEXT NOT NULL,mime TEXT NOT NULL,
  size INTEGER NOT NULL,sha256 TEXT NOT NULL,content BLOB NOT NULL);
CREATE TRIGGER IF NOT EXISTS proof_no_update
 BEFORE UPDATE ON proofs BEGIN SELECT RAISE(ABORT,'proofs are append-only'); END;
CREATE TRIGGER IF NOT EXISTS proof_no_delete
 BEFORE DELETE ON proofs BEGIN SELECT RAISE(ABORT,'proofs are append-only'); END;
CREATE TABLE IF NOT EXISTS events(
  event_id INTEGER PRIMARY KEY, ticket_id TEXT NOT NULL REFERENCES tickets(ticket_id),
  at TEXT NOT NULL, kind TEXT NOT NULL, actor TEXT NOT NULL, detail TEXT NOT NULL);
CREATE TRIGGER IF NOT EXISTS events_no_update
BEFORE UPDATE ON events BEGIN SELECT RAISE(ABORT,'audit events are append-only'); END;
CREATE TRIGGER IF NOT EXISTS events_no_delete
BEFORE DELETE ON events BEGIN SELECT RAISE(ABORT,'audit events are append-only'); END;

"""

def key(issue):
    # Stable across days, quantities, prices and repeated runs.
    return json.dumps([issue["account"],issue["fund_id"],issue["custodian_id"],
                       issue["status"]],separators=(",",":"))


class TicketStore:
    def __init__(self,path):
        self.path=path
        with self.connect() as db:
            db.executescript(SCHEMA)

    def connect(self):
        db=sqlite3.connect(self.path,timeout=10)
        db.row_factory=sqlite3.Row
        db.execute("PRAGMA foreign_keys=ON")
        db.execute("PRAGMA recursive_triggers=ON")
        return db

    @staticmethod
    def event(db,tid,at,kind,actor,detail):
        db.execute("INSERT INTO events(ticket_id,at,kind,actor,detail) VALUES (?,?,?,?,?)",
                   (tid,at,kind,actor,json.dumps(detail,sort_keys=True)))

    def observe_break(self,ticket,run_id,observed_at):
        """One atomic transaction; retrying same run & issue does not duplicate."""
        at=timestamp(observed_at).isoformat()
        issue_key=key(ticket["issue"])
        digest=hashlib.sha256(json.dumps(ticket["issue"],sort_keys=True).encode()).hexdigest()
        with self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            prior=db.execute("SELECT * FROM observations WHERE run_id=? AND issue_key=?",
                             (run_id,issue_key)).fetchone()
            if prior:
                if prior["digest"] != digest:
                    raise ValueError("Same run ID with different data; investigate run integrity.")
                return prior["ticket_id"]
            row=db.execute("SELECT * FROM tickets WHERE issue_key=? AND status <> 'CLOSED'",
                           (issue_key,)).fetchone()
            if row:
                if at < row["last_seen"]:
                    raise ValueError("Stale observation cannot modify active ticket.")
                tid=row["ticket_id"]
                old=json.loads(row["payload"])
                new=dict(old)
                new["issue"]=ticket["issue"]
                # Conservative: never extend SLA or reduce priority automatically.
                new["priority"]=max((old["priority"],ticket["priority"]),key=PRIORITIES.index)
                new["deadline"]=min(old["deadline"],ticket["deadline"])
                new["settlement_cutoff"]=min(old["settlement_cutoff"],ticket["settlement_cutoff"])
                new["sla_hours"]=min(old["sla_hours"],ticket["sla_hours"])
                new["exposure_eur"]=ticket["exposure_eur"]
                new["last_observed_at"]=at
                new["overdue"]=new["deadline"]<=at
                new["priority_reasons"]=ticket["priority_reasons"]
                # If data changed or a pending-close issue reappears, evidence and approvals
                # no longer apply to the latest observation.
                changed=old["issue"]!=new["issue"] or row["status"]=="PENDING_CLOSURE"
                status="OPEN" if changed else row["status"]
                new["status"]=status
                if changed:
                    new.update(verification=None,proposal=None,draft_request=None)
                db.execute("UPDATE tickets SET status=?,payload=?,last_seen=?,match_run=NULL,fund_confirmation=NULL,custodian_confirmation=NULL WHERE ticket_id=?",
                           (status,json.dumps(new),at,tid))
                self.event(db,tid,at,"REOBSERVED","recon-engine",{"run_id":run_id,"changed":changed,"priority":new["priority"],"deadline":new["deadline"]})
            else:
                tid="REC-"+hashlib.sha256((issue_key+"|"+run_id).encode()).hexdigest()[:16].upper()
                new=dict(ticket,ticket_id=tid,last_observed_at=at,status="OPEN")
                db.execute("INSERT INTO tickets(ticket_id,issue_key,status,payload,last_seen) VALUES (?,?,?,?,?)",
                           (tid,issue_key,"OPEN",json.dumps(new),at))
                self.event(db,tid,at,"CREATED",ticket["creator"],{"run_id":run_id})
            db.execute("INSERT INTO observations VALUES (?,?,?,?)",(run_id,issue_key,digest,tid))
            return tid

    def analyst_action(self,tid,action,actor,at,**details):
        """Apply the v0.2 investigation workflow and persist it in one transaction."""
        from ticketing import transition
        instant=timestamp(at)
        at=instant.isoformat()
        with self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            row=db.execute("SELECT * FROM tickets WHERE ticket_id=?",(tid,)).fetchone()
            if not row:
                raise ValueError("Ticket not found.")
            latest=db.execute("SELECT MAX(at) FROM events WHERE ticket_id=?",(tid,)).fetchone()[0]
            if at<latest:
                raise ValueError("Action predates latest event.")
            t=json.loads(row["payload"])
            updated=transition(t,action,actor,instant,**details)
            db.execute("UPDATE tickets SET status=?,payload=? WHERE ticket_id=?",
                       (updated["status"],json.dumps(updated),tid))
            self.event(db,tid,at,action,actor,details)
            return updated

    def attach_proof(self,tid,actor,filename,content,at):
        """Append local evidence; no filename-based filesystem writes."""
        import re,secrets
        if not isinstance(content,bytes) or not 1<=len(content)<=2*1024*1024:
            raise ValueError("Choose an image up to 2 MB.")
        if content.startswith(b"\x89PNG\r\n\x1a\n"):
            mime="image/png"
        elif content.startswith(b"\xff\xd8\xff"):
            mime="image/jpeg"
        elif content[:4]==b"RIFF" and content[8:12]==b"WEBP":
            mime="image/webp"
        else:
            raise ValueError("Only PNG, JPEG or WebP evidence is allowed.")
        filename=re.sub(r"[^a-zA-Z0-9._ -]","_",str(filename).replace("\\","/").split("/")[-1])[:100] or "evidence"
        at=timestamp(at).isoformat();pid=secrets.token_urlsafe(18)
        sha=hashlib.sha256(content).hexdigest()
        with self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            row=db.execute("SELECT status FROM tickets WHERE ticket_id=?",(tid,)).fetchone()
            if not row or row["status"]=="CLOSED":raise ValueError("An active ticket is required.")
            latest=db.execute("SELECT MAX(at) FROM events WHERE ticket_id=?",(tid,)).fetchone()[0]
            if at<latest:raise ValueError("Proof predates the latest recorded event.")
            count=db.execute("SELECT COUNT(*) FROM proofs WHERE ticket_id=?",(tid,)).fetchone()[0]
            if count>=5:raise ValueError("Maximum five proofs per demo ticket.")
            db.execute("INSERT INTO proofs VALUES (?,?,?,?,?,?,?,?,?)",(pid,tid,actor,at,filename,mime,len(content),sha,content))
            self.event(db,tid,at,"PROOF_ATTACHED",actor,{"proof_id":pid,"filename":filename,"mime":mime,"size":len(content),"sha256":sha})
        return pid
    def list_proofs(self,tid):
        with self.connect() as db:
            return [dict(r) for r in db.execute("SELECT proof_id,ticket_id,actor,uploaded_at,filename,mime,size,sha256 FROM proofs WHERE ticket_id=? ORDER BY uploaded_at",(tid,))]
    def read_proof(self,pid):
        with self.connect() as db:
            r=db.execute("SELECT * FROM proofs WHERE proof_id=?",(pid,)).fetchone()
            return dict(r) if r else None

    def observe_match(self,tid,record,run_id,observed_at):
        """Explicit, fresh matched record; never close merely because a row vanished."""
        at=timestamp(observed_at).isoformat()
        with self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            row=db.execute("SELECT * FROM tickets WHERE ticket_id=?",(tid,)).fetchone()
            if not row or row["status"]=="CLOSED":
                raise ValueError("Active ticket required.")
            old=json.loads(row["payload"])
            issue=old["issue"]
            if (record.get("status")!="MATCHED" or record.get("account")!=issue["account"] or
                any(issue[s] is not None and record.get(s)!=issue[s] for s in ("fund_id","custodian_id"))):
                raise ValueError("Latest record is not an exact match for this ticket.")
            if row["match_run"]==run_id:
                return
            if at <= row["last_seen"]:
                raise ValueError("Matching observation must be newer.")
            old["status"]="PENDING_CLOSURE"
            old["last_observed_at"]=at
            old["matched_record"]=record
            old["overdue"]=old["deadline"]<=at
            db.execute("UPDATE tickets SET status=?,payload=?,last_seen=?,match_run=?,fund_confirmation=NULL,custodian_confirmation=NULL WHERE ticket_id=?",
                       ("PENDING_CLOSURE",json.dumps(old),at,run_id,tid))
            self.event(db,tid,at,"MATCH_OBSERVED","recon-engine",{"run_id":run_id,"record":record})

    def confirm_closure(self,tid,side,actor,reference,run_id,at):
        """Both sides confirm the same latest matching observation.
        Actors are demo strings; real roles require authentication.
        """
        at=timestamp(at).isoformat()
        if side not in ("fund","custodian") or not actor.strip() or not reference.strip():
            raise ValueError("Side, analyst and evidence reference required.")
        with self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            row=db.execute("SELECT * FROM tickets WHERE ticket_id=?",(tid,)).fetchone()
            if not row or row["status"]!="PENDING_CLOSURE" or row["match_run"]!=run_id:
                raise ValueError("Confirm latest matching observation only.")
            latest=db.execute("SELECT MAX(at) FROM events WHERE ticket_id=?",(tid,)).fetchone()[0]
            if at<latest:
                raise ValueError("Confirmation cannot predate latest event.")
            field={"fund":"fund_confirmation","custodian":"custodian_confirmation"}[side]
            if row[field]:
                raise ValueError("This side already confirmed.")
            other=row["custodian_confirmation" if side=="fund" else "fund_confirmation"]
            if other and json.loads(other)["actor"]==actor:
                raise ValueError("The two sides need distinct analysts.")
            confirmation=json.dumps({"actor":actor,"reference":reference,"run_id":run_id,"at":at})
            db.execute(f"UPDATE tickets SET {field}=? WHERE ticket_id=?",(confirmation,tid))
            self.event(db,tid,at,"CONFIRMED_"+side.upper(),actor,json.loads(confirmation))
            if other:
                payload=json.loads(row["payload"])
                payload["status"]="CLOSED"
                payload["closed_at"]=at
                db.execute("UPDATE tickets SET status='CLOSED',payload=? WHERE ticket_id=?",(json.dumps(payload),tid))
                self.event(db,tid,at,"CLOSED","recon-engine",{"match_run":run_id})

    def snapshot(self):
        with self.connect() as db:
            return [dict(r) for r in db.execute("SELECT * FROM tickets ORDER BY ticket_id")]
    def history(self,tid):
        with self.connect() as db:
            return [dict(r) for r in db.execute("SELECT * FROM events WHERE ticket_id=? ORDER BY event_id",(tid,))]


def demo(path):
    store=TicketStore(path)
    data=Path(__file__).parent/"data"
    f,c,b=[read_trades(data/f"{n}.csv") for n in ("fund","custodian","broker")]
    issue=next(r for r in reconcile(f,c,b) if r["status"]=="QUANTITY_MISMATCH")
    now=datetime(2026,12,22,10,tzinfo=timezone.utc)
    cutoff=now+timedelta(days=2)
    ticket=make_ticket(issue,f,c,creator="recon-engine",now=now,cutoff=cutoff,fx=FX)
    tid=store.observe_break(ticket,"run-001",now)
    assert store.observe_break(ticket,"run-001",now)==tid
    tomorrow=now+timedelta(days=1)
    repeated=make_ticket(issue,f,c,creator="recon-engine",now=tomorrow,cutoff=cutoff,fx=FX)
    assert store.observe_break(repeated,"run-002",tomorrow)==tid
    # Fictional correction occurs outside our engine. Rerun against a corrected copy.
    corrected=[dict(r,quantity="180") if r["trade_id"]=="102" else r for r in f]
    matched=next(r for r in reconcile(corrected,c,b) if r["fund_id"]=="102")
    at=tomorrow+timedelta(minutes=5)
    store.observe_match(tid,matched,"run-003",at)
    store.confirm_closure(tid,"fund","Analyst-A","DEMO-FUND-CHECK","run-003",at+timedelta(minutes=1))
    store.confirm_closure(tid,"custodian","Analyst-B","DEMO-CUSTODIAN-CHECK","run-003",at+timedelta(minutes=2))
    return {"synthetic":True,"tickets":store.snapshot(),"history":store.history(tid)}

if __name__=="__main__":
    import tempfile
    with tempfile.TemporaryDirectory() as d:
        print(json.dumps(demo(Path(d)/"demo.db"),indent=2))
