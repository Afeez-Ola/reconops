"""Policy-gated agent workflow sandbox. No SMTP, real contact, or live ledger calls.

The actors are deterministic task agents (rules + tools), not an LLM service.
All transport, identity, documents, and transaction data are fictional.
"""
import base64
import hashlib
import json
from datetime import datetime,timedelta,timezone
from decimal import Decimal
from pathlib import Path
from ticket_store import TicketStore
from ticketing import make_ticket,FX,timestamp
from reconcile import reconcile,read_trades
from access import AccessService

CONTACTS={"broker":"executions@broker.example","custodian":"settlements@custodian.example"}
ANALYST="ava.morgan@recon.example"
SUPERVISOR="noah.reed@recon.example"
SCHEMA="""
CREATE TABLE IF NOT EXISTS agent_cases(
 ticket_id TEXT PRIMARY KEY REFERENCES tickets(ticket_id),analyst TEXT NOT NULL,supervisor TEXT NOT NULL,
 created_at TEXT NOT NULL,cutoff TEXT NOT NULL,issue_digest TEXT NOT NULL,diagnoses TEXT NOT NULL,escalated INTEGER NOT NULL DEFAULT 0);
CREATE TABLE IF NOT EXISTS agent_drafts(
 draft_id TEXT PRIMARY KEY,ticket_id TEXT NOT NULL REFERENCES agent_cases(ticket_id),
 recipient TEXT NOT NULL,recipient_kind TEXT NOT NULL,subject TEXT NOT NULL,body TEXT NOT NULL,
 digest TEXT NOT NULL,created_at TEXT NOT NULL,status TEXT NOT NULL,approved_by TEXT,
 execution_id TEXT NOT NULL,account TEXT NOT NULL,thread_id TEXT UNIQUE);
CREATE TABLE IF NOT EXISTS agent_alerts(
 event_key TEXT PRIMARY KEY,ticket_id TEXT NOT NULL,at TEXT NOT NULL,kind TEXT NOT NULL,
 recipient TEXT NOT NULL,cc TEXT NOT NULL,message TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS mock_mail(
 message_id TEXT PRIMARY KEY,thread_id TEXT NOT NULL,draft_id TEXT NOT NULL REFERENCES agent_drafts(draft_id),
 at TEXT NOT NULL,direction TEXT NOT NULL,sender TEXT NOT NULL,recipient TEXT NOT NULL,subject TEXT NOT NULL,
 body TEXT NOT NULL,account TEXT NOT NULL,execution_id TEXT NOT NULL,quantity TEXT,proof_id TEXT);
CREATE TRIGGER IF NOT EXISTS mock_mail_no_delete BEFORE DELETE ON mock_mail BEGIN SELECT RAISE(ABORT,'mail append-only');END;
CREATE TRIGGER IF NOT EXISTS mock_mail_no_update BEFORE UPDATE ON mock_mail BEGIN SELECT RAISE(ABORT,'mail append-only');END;
"""

def digest(obj):return hashlib.sha256(json.dumps(obj,sort_keys=True,separators=(",",":")).encode()).hexdigest()
def iso(t):return timestamp(t).isoformat()

def diagnose(issue):
    """Provide hypotheses and explicit unknowns. No confidence scores invented."""
    if issue["status"]=="QUANTITY_MISMATCH":
        broker=issue.get("broker_evidence",[]);b=broker[0] if len(broker)==1 else None
        observed=f'Fund reports {issue["fund_quantity"]}; custodian reports {issue["custodian_quantity"]}.'
        reference=f'One broker execution record {b["execution_id"]} reports {b["quantity"]}.' if b else "No unique matching broker execution record."
        return [
            {"hypothesis":"Partial fill or later execution amendment","evidence_for":[observed,reference],"evidence_against":["No fill-level or amendment history was supplied."],"next_check":"Request execution-level fill, cancellation and amendment history.","conclusion":"Plausible, unconfirmed"},
            {"hypothesis":"Reporting cutoff or stale snapshot","evidence_for":[observed],"evidence_against":["The demo snapshots were declared aligned; no ingest-time discrepancies are available."],"next_check":"Check actual extract generation times and settlement status.","conclusion":"Plausible, unconfirmed"},
            {"hypothesis":"Incorrect booking or transformation","evidence_for":[observed,reference],"evidence_against":["The mismatch alone does not establish which mapping or booking rule failed."],"next_check":"Trace source execution ID through both ingestion/booking logs.","conclusion":"Plausible, unconfirmed"}]
    return [
        {"hypothesis":"Missing or inconsistent record","evidence_for":[f'Reconciliation classified {issue["status"].replace("_"," ").lower()}.'],"evidence_against":["Classification is not proof of cause."],"next_check":"Compare account, execution reference, source data and transaction lifecycle.","conclusion":"Unconfirmed"},
        {"hypothesis":"Timing or identifier mapping issue","evidence_for":["A delayed extract or changed ID can produce an apparent break."],"evidence_against":["No timing or mapping evidence is available yet."],"next_check":"Check extract times, settlement and mapping reference.","conclusion":"Unconfirmed"}]

def approved_message(issue,kind,execution_id):
    """An allowlisted template; no free-form agent-directed recipient or prompt."""
    if kind not in CONTACTS:raise ValueError("Contact not preapproved.")
    # Use only trade reference, quantity and account needed for validation.
    return (f"Verification request: {execution_id}",
            f"Training simulation: please verify executed quantity and final settlement status for execution {execution_id}, account {issue['account']}. Fund quantity: {issue.get('fund_quantity') or 'not present'}; custodian quantity: {issue.get('custodian_quantity') or 'not present'}. Please return execution reference and confirmed quantity. No correction is authorized by this request.")

class AgentWorkflow:
    def __init__(self,store,access):
        self.store,self.access=store,access
        with store.connect() as db:db.executescript(SCHEMA)

    @staticmethod
    def _record(db,tid,at,kind,actor,detail):
        TicketStore.event(db,tid,at,kind,actor,detail)
    def _case(self,db,tid):
        row=db.execute("SELECT * FROM agent_cases WHERE ticket_id=?",(tid,)).fetchone()
        if not row:raise ValueError("Agent workflow not initialized.")
        return row
    def prepare(self,tid,now):
        at=iso(now)
        with self.store.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            row=db.execute("SELECT * FROM tickets WHERE ticket_id=?",(tid,)).fetchone()
            if not row or row["status"]=="CLOSED":raise ValueError("Active case required.")
            p=json.loads(row["payload"]);issue=p["issue"];cutoff=p["settlement_cutoff"]
            if at>=cutoff:raise ValueError("Settlement cutoff passed; manual review required.")
            if db.execute("SELECT 1 FROM agent_cases WHERE ticket_id=?",(tid,)).fetchone():return
            # Trusted synthetic contact plan is only configured for F001.
            if issue["account"]!="F001":raise ValueError("No approved communication routing for this account.")
            broker=issue.get("broker_evidence",[])
            ref=issue.get("execution_id") or (broker[0]["execution_id"] if len(broker)==1 else None)
            if not ref:raise ValueError("Cannot contact externally without a verified execution reference.")
            results=diagnose(issue)
            db.execute("INSERT INTO agent_cases(ticket_id,analyst,supervisor,created_at,cutoff,issue_digest,diagnoses) VALUES (?,?,?,?,?,?,?)",
                       (tid,ANALYST,SUPERVISOR,at,cutoff,digest(issue),json.dumps(results)))
            for kind in CONTACTS:
                subject,body=approved_message(issue,kind,ref);did="D-"+digest([tid,kind])[:12]
                dg=digest([CONTACTS[kind],subject,body])
                db.execute("INSERT INTO agent_drafts(draft_id,ticket_id,recipient,recipient_kind,subject,body,digest,created_at,status,execution_id,account) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                    (did,tid,CONTACTS[kind],kind,subject,body,dg,at,"PENDING_APPROVAL",ref,issue["account"]))
            self._record(db,tid,at,"AGENT_DIAGNOSIS_PREPARED","agent:investigation",{"hypotheses":len(results),"status":"Unconfirmed alternatives"})
            self._record(db,tid,at,"AGENT_DRAFTS_PREPARED","agent:communications",{"count":2,"status":"Waiting for analyst approval"})
            self._alert(db,tid,at,"APPROVAL_REQUEST",ANALYST,"","Review two proposed queries before cutoff.",tid+":initial")
    @staticmethod
    def _alert(db,tid,at,kind,recipient,cc,message,key):
        cur=db.execute("INSERT OR IGNORE INTO agent_alerts VALUES (?,?,?,?,?,?,?)",(key,tid,at,kind,recipient,cc,message))
        if cur.rowcount:
            TicketStore.event(db,tid,at,kind,"agent:communications",{"recipient":recipient,"cc":cc,"message":message})
    def tick(self,now):
        """One scheduler iteration. Deduplicated; no repeat storm if scheduler was down."""
        at=iso(now)
        with self.store.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            cases=db.execute("SELECT * FROM agent_cases").fetchall()
            for c in cases:
                tid=c["ticket_id"]
                pending=db.execute("SELECT COUNT(*) FROM agent_drafts WHERE ticket_id=? AND status='PENDING_APPROVAL'",(tid,)).fetchone()[0]
                if not pending:continue
                ticket=db.execute("SELECT status FROM tickets WHERE ticket_id=?",(tid,)).fetchone()
                if not ticket or ticket["status"]=="CLOSED":
                    db.execute("UPDATE agent_drafts SET status='CANCELLED' WHERE ticket_id=? AND status='PENDING_APPROVAL'",(tid,));continue
                cutoff=datetime.fromisoformat(c["cutoff"]);started=datetime.fromisoformat(c["created_at"])
                elapsed=int((timestamp(now)-started).total_seconds()//60)
                left=int((cutoff-timestamp(now)).total_seconds()//60)
                if left<=0:
                    db.execute("UPDATE agent_drafts SET status='EXPIRED' WHERE ticket_id=? AND status='PENDING_APPROVAL'",(tid,))
                    self._alert(db,tid,at,"SETTLEMENT_CUTOFF_ALERT",c["supervisor"],c["analyst"],"Cutoff reached; manual exception handling required.",tid+":cutoff")
                    continue
                if elapsed>=5:
                    slot=elapsed//5
                    self._alert(db,tid,at,"APPROVAL_REMINDER",c["analyst"],"",f"{pending} queries awaiting approval; {left} minutes to cutoff.",f"{tid}:reminder:{slot}")
                if not c["escalated"] and (elapsed>=15 or left<=15):
                    self._alert(db,tid,at,"SUPERVISOR_ESCALATION",c["supervisor"],c["analyst"],f"Approval still pending; {left} minutes to settlement. Review ticket {tid}.",tid+":escalation")
                    db.execute("UPDATE agent_cases SET escalated=1 WHERE ticket_id=?",(tid,))
    def approve(self,token,draft_id,approved_digest,now):
        """Approver identity comes from local authenticated access, not caller role."""
        u=self.access._identify(token);at=iso(now)
        with self.store.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            d=db.execute("SELECT * FROM agent_drafts WHERE draft_id=?",(draft_id,)).fetchone()
            if not d:raise PermissionError("Draft unavailable.")
            c=self._case(db,d["ticket_id"]);p=json.loads(db.execute("SELECT payload FROM tickets WHERE ticket_id=?",(d["ticket_id"],)).fetchone()[0])
            permitted=(u.role=="FUND_ANALYST" and u.username==c["analyst"]) or (u.role=="SUPERVISOR" and u.username==c["supervisor"] and c["escalated"])
            if not permitted or u.account!=d["account"]:raise PermissionError("Approval not authorized.")
            if d["status"]!="PENDING_APPROVAL":return False
            if at>=c["cutoff"] or p["status"]=="CLOSED" or digest(p["issue"])!=c["issue_digest"]:
                raise ValueError("Stale draft or cutoff reached; manual review required.")
            if approved_digest!=d["digest"] or digest([d["recipient"],d["subject"],d["body"]])!=d["digest"]:
                raise ValueError("Approval does not match the reviewed message.")
            if CONTACTS.get(d["recipient_kind"])!=d["recipient"]:raise PermissionError("Recipient no longer approved.")
            mid="MOCK-"+digest([draft_id,"out"])[:16];thread="T-"+digest([draft_id,"thread"])[:16]
            db.execute("INSERT INTO mock_mail VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (mid,thread,draft_id,at,"OUTBOUND","agent@recon.example",d["recipient"],d["subject"],d["body"],d["account"],d["execution_id"],None,None))
            db.execute("UPDATE agent_drafts SET status='SENT_SIMULATED',approved_by=?,thread_id=? WHERE draft_id=?",(u.username,thread,draft_id))
            self._record(db,d["ticket_id"],at,"AGENT_QUERY_APPROVED",u.username,{"recipient":d["recipient"],"draft_id":draft_id})
            self._record(db,d["ticket_id"],at,"AGENT_QUERY_SENT_SIMULATED","agent:communications",{"recipient":d["recipient"],"thread_id":thread})
            return True

    def fake_mail_reply(self,draft_id,quantity,now,*,sender=None,account=None,execution_id=None):
        """Trusted MOCK transport fixture (not a public request API or real sender authentication)."""
        with self.store.connect() as db:
            d=db.execute("SELECT * FROM agent_drafts WHERE draft_id=?",(draft_id,)).fetchone()
        if not d or d["status"]!="SENT_SIMULATED":raise ValueError("No approved outgoing query.")
        q=Decimal(str(quantity))
        if not q.is_finite() or q<=0:raise ValueError("Invalid reply quantity.")
        return {"message_id":"MOCK-"+digest([draft_id,"reply",str(quantity),iso(now)])[:16],"thread_id":d["thread_id"],"draft_id":draft_id,"at":iso(now),
            "sender":sender or d["recipient"],"recipient":"agent@recon.example","subject":"Re: "+d["subject"],
            "body":f"Simulated confirmation: execution {execution_id or d['execution_id']}, confirmed {q} shares.",
            "account":account or d["account"],"execution_id":execution_id or d["execution_id"],"quantity":str(q)}

    def accept_mock_reply(self,reply,proof_image,now):
        """Record trusted fixture correspondence + image; never advance workflow status."""
        at=iso(now)
        with self.store.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            d=db.execute("SELECT * FROM agent_drafts WHERE draft_id=?",(reply["draft_id"],)).fetchone()
            if not d or d["status"] not in ("SENT_SIMULATED","REPLY_RECORDED") or not d["thread_id"]:
                raise ValueError("Correspondence has no approved outgoing request.")
            if reply["sender"]!=CONTACTS.get(d["recipient_kind"]) or reply["sender"]!=d["recipient"] or reply["thread_id"]!=d["thread_id"] or reply["account"]!=d["account"] or reply["execution_id"]!=d["execution_id"]:
                raise ValueError("Reply failed sender, account, execution or thread verification.")
            if db.execute("SELECT 1 FROM mock_mail WHERE message_id=?",(reply["message_id"],)).fetchone():return False
            if d["status"]!="SENT_SIMULATED":raise ValueError("Additional reply requires manual review.")
            if not proof_image or len(proof_image)>2*1024*1024 or not proof_image.startswith(b"\x89PNG\r\n\x1a\n"):
                raise ValueError("A PNG proof capture is required.")
            q=Decimal(reply["quantity"])
            if not q.is_finite() or q<=0:raise ValueError("Invalid confirmed quantity.")
            tid=d["ticket_id"];proof_id="P-"+digest([reply["message_id"],"proof"])[:24]
            latest=db.execute("SELECT MAX(at) FROM events WHERE ticket_id=?",(tid,)).fetchone()[0]
            if at<latest:raise ValueError("Reply precedes latest ticket event.")
            count=db.execute("SELECT COUNT(*) FROM proofs WHERE ticket_id=?",(tid,)).fetchone()[0]
            if count>=5:raise ValueError("Proof storage limit reached; manual evidence review required.")
            row=db.execute("SELECT status FROM tickets WHERE ticket_id=?",(tid,)).fetchone()
            if row["status"]=="CLOSED":raise ValueError("Ticket already closed.")
            sha=hashlib.sha256(proof_image).hexdigest()
            db.execute("INSERT INTO proofs VALUES (?,?,?,?,?,?,?,?,?)",(proof_id,tid,"agent:communications",at,reply["message_id"]+".png","image/png",len(proof_image),sha,proof_image))
            db.execute("INSERT INTO mock_mail VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",(reply["message_id"],reply["thread_id"],reply["draft_id"],reply["at"],"INBOUND",reply["sender"],reply["recipient"],reply["subject"],reply["body"],reply["account"],reply["execution_id"],reply["quantity"],proof_id))
            db.execute("UPDATE agent_drafts SET status='REPLY_RECORDED' WHERE draft_id=?",(d["draft_id"],))
            self._record(db,tid,at,"AGENT_REPLY_EVIDENCE_READY","agent:communications",{"message_id":reply["message_id"],"proof_id":proof_id,"sender":reply["sender"],"confirmed_quantity":reply["quantity"],"status":"Analyst review required"})
            c=self._case(db,tid)
            self._alert(db,tid,at,"ANALYST_REVIEW_REQUEST",c["analyst"],"","Verified simulated reply and proof ready. Review and advance ticket manually.",reply["message_id"]+":review")
            return True
    def snapshot(self):
        with self.store.connect() as db:
            cases=[dict(r) for r in db.execute("SELECT * FROM agent_cases")]
            for c in cases:c["diagnoses"]=json.loads(c["diagnoses"])
            return {"simulation":True,"cases":cases,"drafts":[dict(r) for r in db.execute("SELECT * FROM agent_drafts")],
                    "alerts":[dict(r) for r in db.execute("SELECT * FROM agent_alerts ORDER BY at,kind")],
                    "mail":[dict(r) for r in db.execute("SELECT * FROM mock_mail ORDER BY at,message_id")]}

def render_mock_email_png(reply):
    """Render a fictional email receipt as a proof image; optional Pillow.
    Never label this as a screenshot of a real broker or custodian mailbox.
    """
    import io,textwrap
    from PIL import Image,ImageDraw,ImageFont
    img=Image.new("RGB",(1100,530),"#ffffff")
    draw=ImageDraw.Draw(img)
    try: font=ImageFont.truetype("DejaVuSans.ttf",22);head=ImageFont.truetype("DejaVuSans-Bold.ttf",28)
    except OSError:font=ImageFont.load_default();head=font
    draw.rectangle((0,0,1100,86),fill="#173a3e")
    draw.text((28,20),"ReconOps · SIMULATED EMAIL RECEIPT",font=head,fill="white")
    y=112
    for line in (f"From: {reply['sender']}",f"To: {reply['recipient']}",
                 f"Message reference: {reply['message_id']}",f"Execution: {reply['execution_id']} · Account: {reply['account']}",
                 f"Date: {reply['at']}"):
        draw.text((28,y),line,font=font,fill="#18333a");y+=44
    y+=18
    for line in textwrap.wrap(reply["body"],width=75):
        draw.text((28,y),line,font=font,fill="#18333a");y+=36
    draw.text((28,480),"Fictional provider fixture. Not a real mailbox screenshot.",font=font,fill="#8d3030")
    stream=io.BytesIO();img.save(stream,format="PNG");return stream.getvalue()

def setup_demo(path):
    store=TicketStore(path);access=AccessService(store)
    data=Path(__file__).parent/"data"
    f,c,b=[read_trades(data/f"{n}.csv") for n in ("fund","custodian","broker")]
    b=[dict(r,quantity="190") if r["execution_id"]=="E102" else r for r in b]
    issue=next(r for r in reconcile(f,c,b) if r["status"]=="QUANTITY_MISMATCH")
    now=datetime(2026,12,22,10,tzinfo=timezone.utc)
    ticket=make_ticket(issue,f,c,creator="recon-engine",now=now,cutoff=now+timedelta(minutes=30),fx=FX,assigned_owner=ANALYST)
    tid=store.observe_break(ticket,"agent-demo",now);workflow=AgentWorkflow(store,access)
    # Only for a fresh sandbox. Random passwords are never committed or printed.
    import secrets
    tokens={}
    for name,role in ((ANALYST,"FUND_ANALYST"),(SUPERVISOR,"SUPERVISOR")):
        password=secrets.token_urlsafe(24)
        access.provision_demo_user(name,password,role,"F001");tokens[role]=access.login(name,password)
    workflow.prepare(tid,now)
    return store,workflow,tid,now,tokens

def simulate(path,proof_renderer=render_mock_email_png):
    store,workflow,tid,now,tokens=setup_demo(path)
    for minute in (5,10,15):workflow.tick(now+timedelta(minutes=minute))
    for draft in workflow.snapshot()["drafts"]:
        workflow.approve(tokens["SUPERVISOR"],draft["draft_id"],draft["digest"],now+timedelta(minutes=17))
    workflow.tick(now+timedelta(minutes=20))  # No pending approvals; no further reminders.
    proof_images=[]
    for draft in workflow.snapshot()["drafts"]:
        reply=workflow.fake_mail_reply(draft["draft_id"],190,now+timedelta(minutes=22))
        image=proof_renderer(reply);workflow.accept_mock_reply(reply,image,now+timedelta(minutes=22))
        proof_images.append({"filename":reply["message_id"]+".png","base64":base64.b64encode(image).decode(),"label":"Rendered synthetic email receipt"})
    result=workflow.snapshot()
    result["proof_images"]=proof_images
    result["ticket_status"]=store.snapshot()[0]["status"]
    result["ticket_id"]=tid
    result["note"]="Human review required. No financial record changed or external mail sent."
    return result

if __name__=="__main__":
    import argparse,tempfile
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--include-proof",action="store_true",help="Include rendered fictional email proof images.")
    args=parser.parse_args()
    with tempfile.TemporaryDirectory() as d:
        try:report=simulate(Path(d)/"agent.db")
        except ImportError:
            raise SystemExit("Install optional Pillow package to render simulated email proof: python -m pip install Pillow")
        print(json.dumps(report if args.include_proof else {k:v for k,v in report.items() if k!="proof_images"},indent=2))
