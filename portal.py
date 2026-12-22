"""Local-only HTTP portal for the synthetic ReconOps project."""
import argparse
from datetime import datetime,timezone,timedelta
from html import escape
from http.cookies import SimpleCookie
from http.server import BaseHTTPRequestHandler,HTTPServer
import json
from pathlib import Path
import secrets
import time
from urllib.parse import urlparse,parse_qs,quote
from access import AccessService, INVESTIGATION
from onboarding import Onboarding,LocalOutbox
from dashboard import build_metrics,demo_store
from ticket_store import TicketStore

ROOT=Path(__file__).parent
STYLE="""
:root{--ink:#16313b;--muted:#526773;--paper:#edf3f4;--teal:#075d62;--line:#cbd8dc}
*{box-sizing:border-box}body{margin:0;color:var(--ink);background:var(--paper);font:16px/1.5 Arial,sans-serif}
header{background:#153743;color:white;padding:22px max(20px,calc((100vw - 1100px)/2));display:flex;justify-content:space-between;align-items:center;gap:12px;flex-wrap:wrap}
header a{color:white}header form{margin:0}main{max-width:1100px;margin:auto;padding:28px 20px 60px}h1,h2{font-family:Georgia,serif;font-weight:normal;line-height:1.15}h1{font-size:clamp(28px,5vw,43px);margin:0 0 20px}h2{font-size:24px}p{max-width:70ch}.panel{background:white;border:1px solid var(--line);padding:24px;max-width:540px;margin:12px auto}.muted{color:var(--muted);font-size:14px}.alert{padding:10px;border:1px solid #d5aaaa;background:#fff0ee;color:#8e292c}
label{display:block;font-weight:bold;margin:13px 0 5px}input,select,textarea,button{font:16px Arial,sans-serif;min-height:44px;border:1px solid #7d969c;border-radius:4px;padding:10px;max-width:100%}input,textarea,select{width:100%}textarea{min-height:92px}button{background:var(--teal);color:white;cursor:pointer;margin-top:15px}header button{margin:0;background:transparent;border-color:white}a{color:var(--teal)}a:focus-visible,button:focus-visible,input:focus-visible{outline:3px solid #57c5c6;outline-offset:3px}
.metrics{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:12px;margin:22px 0}.metric{background:white;border:1px solid var(--line);padding:15px}.metric b{font:32px Georgia,serif;display:block;margin:6px 0}.tablewrap{overflow:auto;background:white;border:1px solid var(--line)}table{border-collapse:collapse;min-width:770px;width:100%;text-align:left}th,td{padding:13px;border-bottom:1px solid var(--line)}th{background:#e2ebed}.warn{color:#982d30;font-weight:bold}.details{background:white;padding:18px;border:1px solid var(--line);margin:14px 0}pre{white-space:pre-wrap;overflow-wrap:anywhere;font-size:13px;background:#edf3f4;padding:12px}.row{display:flex;gap:12px;flex-wrap:wrap}.row a{padding:10px}.stack{display:grid;grid-template-columns:1fr 1fr;gap:14px}@media(max-width:780px){.metrics{grid-template-columns:repeat(2,1fr)}.stack{grid-template-columns:1fr}.panel{padding:18px}.metric b{font-size:25px}}
"""
def e(value):return escape(str(value),quote=True)
def label(value):return value.replace("_"," ").title()
def formfield(name,title,type="text",required=True,extra=""):
    return f'<label for="{e(name)}">{e(title)}</label><input id="{e(name)}" name="{e(name)}" type="{e(type)}" {"required" if required else ""} {extra}>'
def csrf(s):return f'<input type="hidden" name="csrf" value="{e(s["csrf"])}">'
def page(title,body,session,user=None):
    nav=(f'<span>{e(user.username)} · {e(label(user.role))}</span><form method="post" action="/logout">{csrf(session)}<button>Sign out</button></form>' if user else '<a href="/login">Sign in</a>')
    return f'<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><title>{e(title)} | ReconOps</title><style>{STYLE}</style></head><body><header><strong><a href="/">ReconOps</a></strong><span>Fictional investment operations demo</span>{nav}</header><main>{body}</main></body></html>'

class Portal:
    def __init__(self,store,access,onboarding,now=None):
        self.store,self.access,self.onboarding=store,access,onboarding
        self.sessions={}
        self.now=now or (lambda:datetime.now(timezone.utc))
        self.attempts={}
    def new_session(self):
        sid=secrets.token_urlsafe(32)
        s={"csrf":secrets.token_urlsafe(24),"auth":None,"challenge":None,"expiry":time.monotonic()+3600}
        self.sessions[sid]=s
        return sid,s
    def from_cookie(self,cookie):
        jar=SimpleCookie()
        try:jar.load(cookie or "")
        except Exception:return self.new_session()
        sid=jar["recon_sid"].value if "recon_sid" in jar else ""
        s=self.sessions.get(sid)
        if not s or time.monotonic()>s["expiry"]:
            self.sessions.pop(sid,None);return self.new_session()
        return sid,s
    def allowed_attempt(self,key,limit=12):
        now=time.monotonic()
        old=[t for t in self.attempts.get(key,[]) if now-t<300]
        if len(old)>=limit:return False
        self.attempts[key]=old+[now]
        return True
    def user(self,s):
        u=self.access._identify(s.get("auth"))
        self.onboarding.validate_employee_session(u)
        return u
    def login_page(self,s,message=""):
        body=f'<div class="panel"><h1>Employee sign in</h1><p class="muted">Use your assigned ReconOps corporate username.</p>{self.alert(message)}<form method="post" action="/login">{csrf(s)}{formfield("email","Corporate username","email")}{formfield("password","Password","password",extra="autocomplete=current-password")}<button>Sign in</button></form><p><a href="/onboard">Activate your preapproved employee account</a></p></div>'
        return page("Sign in",body,s)
    def onboard_page(self,s):
        return page("Onboard",f'<div class="panel"><h1>Activate employee account</h1><p>Enter the details already supplied to the fictional HR directory. You cannot select a role.</p><form method="post" action="/onboard">{csrf(s)}{formfield("employee_id","Employee ID")}{formfield("first","First name")}{formfield("last","Last name")}{formfield("contact","Preapproved contact email","email")}<button>Request verification code</button></form><p class="muted">Demo only: messages are delivered to the local operator outbox; no emails are sent.</p></div>',s)
    def activate_page(self,s,message=""):
        return page("Verify contact",f'<div class="panel"><h1>Verify contact and set password</h1><p>If your supplied data matches an active employee in the directory, an eight-digit code is in the demo outbox.</p>{self.alert(message)}<form action="/activate" method="post">{csrf(s)}{formfield("code","Verification code",extra="inputmode=numeric maxlength=8 autocomplete=one-time-code")}{formfield("password","Choose password (12–128 characters)","password",extra="minlength=12 maxlength=128 autocomplete=new-password")}<button>Activate account</button></form></div>',s)
    @staticmethod
    def alert(message):return f'<p class="alert" role="alert">{e(message)}</p>' if message else ""
    def dashboard(self,s,u):
        m=build_metrics(self.store,self.now(),account=u.account)
        def metric(name,value):return f'<div class="metric">{e(name)}<b>{e(value)}</b></div>'
        summary="".join([metric("Overdue / near SLA",f'{m["overdue"]} / {m["at_risk"]}'),
                         metric("Awaiting approval",m["approvals"]),metric("Stale",m["stale"]),
                         metric("Known exposure",f'€{float(m["known_exposure_eur"]):,.0f}')])
        rows=""
        for r in m["rows"]:
            rows+=f'<tr><td><a href="/ticket/{quote(r["ticket_id"])}">{e(r["ticket_id"])}</a><br><span class="muted">Fund {e(r["fund_id"] or "—")} / Custodian {e(r["custodian_id"] or "—")}</span></td><td>{e(label(r["issue"]))}</td><td>{e(label(r["status"]))}</td><td>{e(r["priority"])}</td><td class="{"warn" if r["sla_breached"] else ""}">{e(r["sla_minutes_left"])} min</td><td class="{"warn" if r["stale"] else ""}">{e(r["inactive_minutes"])} / {e(r["inactivity_limit_minutes"])} min</td></tr>'
        return page("Dashboard",f'<h1>Operations dashboard</h1><p class="muted">Account {e(u.account)} · As of {e(m["as_of"])} · Synthetic data, local demonstration</p><div class="metrics">{summary}</div><h2>Active reconciliation exceptions</h2><div class="tablewrap"><table><thead><tr><th>Ticket</th><th>Issue</th><th>Status</th><th>Priority</th><th>SLA remaining</th><th>Inactivity / limit</th></tr></thead><tbody>{rows or "<tr><td colspan=6>No active exceptions</td></tr>"}</tbody></table></div><p class="muted">Known exposure is indicative aggregate notional, not realized P&amp;L. The dashboard reads current local ticket state.</p>',s,u)
    def ticket_page(self,s,u,tid,message=""):
        row=self.access._ticket(u,tid)
        t=json.loads(row["payload"]);status=row["status"]
        history=self.access.history(s["auth"],tid)
        form=""
        def action(name,fields,caption):
            return f'<form class="details" method="post" action="/ticket/{quote(tid)}">{csrf(s)}<input type="hidden" name="action" value="{name}">{fields}<button>{e(caption)}</button></form>'
        if u.role=="FUND_ANALYST" and t["owner"] in (u.username,"Operations queue"):
            if status=="OPEN":
                form=action("REQUEST_VERIFICATION",formfield("request","Draft verification request"),"Save verification request")
            elif status=="AWAITING_VERIFICATION":
                fields="".join([formfield("broker_reference","Broker proof reference"),formfield("broker_quantity","Broker-confirmed quantity","number",extra="step=any min=0.000001"),formfield("custodian_response_reference","Custodian confirmation reference"),formfield("custodian_confirmed_quantity","Custodian-confirmed quantity","number",extra="step=any min=0.000001")])
                form=action("RECORD_VERIFICATION",fields,"Record verification")
            elif status=="VERIFIED" and t["issue"]["status"]=="QUANTITY_MISMATCH":
                form=action("PROPOSE_CORRECTION","", "Propose correction")
        if u.role=="SUPERVISOR" and status=="PENDING_APPROVAL":
            form=action("APPROVE","<p>Review evidence before approval. No ledger writes are performed.</p>","Approve proposed correction")
        if u.role in ("FUND_ANALYST","CUSTODIAN_ANALYST") and status=="PENDING_CLOSURE":
            form=action("CONFIRM_CLOSURE",formfield("reference","Resolution evidence reference"),"Confirm resolution for my side")
        return page("Ticket",f'<p><a href="/dashboard">← Dashboard</a></p><h1>{e(tid)}</h1><p>{e(label(t["issue"]["status"]))} · {e(label(status))} · {e(t["priority"])}</p>{self.alert(message)}<div class="stack"><div class="details"><h2>Issue and evidence</h2><pre>{e(json.dumps(t["issue"],indent=2))}</pre><h2>Current proposal</h2><pre>{e(json.dumps(t.get("proposal"),indent=2))}</pre></div><div class="details"><h2>Audit events</h2><pre>{e(json.dumps(history,indent=2))}</pre></div></div>{form or "<p>No permitted workflow actions in this state.</p>"}',s,u)

    def dispatch(self,method,path,fields,session_id,s,remote):
        # Return status, body, session id, redirect location.
        def view(body,status=200):return status,body,session_id,None
        def redirect(path,sid=session_id):return 303,"",sid,path
        if method=="POST" and (not fields.get("csrf") or not secrets.compare_digest(fields["csrf"],s["csrf"])):
            return view(page("Forbidden","<h1>Invalid form token.</h1>",s),403)
        if path=="/":return redirect("/dashboard" if s.get("auth") else "/login")
        if path=="/login":
            if method=="GET":return view(self.login_page(s))
            if not self.allowed_attempt((remote,"login")):return view(self.login_page(s,"Please wait before retrying."),429)
            token=None
            try:
                token=self.access.login(fields.get("email","").strip().lower(),fields.get("password",""))
                self.onboarding.validate_employee_session(self.access._identify(token))
            except PermissionError:
                if token:self.access.logout(token)
                return view(self.login_page(s,"Invalid credentials or inactive account."),401)
            if s.get("auth"):self.access.logout(s["auth"])
            self.sessions.pop(session_id,None)
            sid,new=self.new_session();new["auth"]=token
            return redirect("/dashboard",sid)
        if path=="/onboard":
            if method=="GET":return view(self.onboard_page(s))
            if not self.allowed_attempt((remote,"onboard")):return view(page("Wait","<h1>Try again later.</h1>",s),429)
            s["challenge"]=self.onboarding.request_code(fields.get("employee_id",""),fields.get("first",""),fields.get("last",""),fields.get("contact",""))
            return redirect("/activate")
        if path=="/activate":
            if method=="GET":return view(self.activate_page(s))
            try:alias=self.onboarding.activate(s.get("challenge") or "",fields.get("code",""),fields.get("password",""))
            except ValueError as ex:return view(self.activate_page(s,str(ex)),400)
            s["challenge"]=None
            return view(page("Account created",f'<div class="panel"><h1>Account created</h1><p>Your assigned corporate username is <strong>{e(alias)}</strong>. Your directory role was assigned automatically.</p><p><a href="/login">Sign in with the password you chose</a></p></div>',s))
        if path=="/logout" and method=="POST":
            self.access.logout(s.get("auth"));self.sessions.pop(session_id,None)
            sid,_=self.new_session();return redirect("/login",sid)
        try:u=self.user(s)
        except PermissionError:return redirect("/login")
        if path=="/dashboard" and method=="GET":return view(self.dashboard(s,u))
        if path.startswith("/ticket/"):
            tid=path.split("/")[-1]
            try:
                row=self.access._ticket(u,tid)
                if method=="POST":
                    a=fields.get("action","")
                    if a=="CONFIRM_CLOSURE":
                        self.access.confirm_closure(s["auth"],tid,fields.get("reference",""),row["match_run"],self.now())
                    else:
                        allowed_fields={"REQUEST_VERIFICATION":("request",),"RECORD_VERIFICATION":("broker_reference","broker_quantity","custodian_response_reference","custodian_confirmed_quantity"),"PROPOSE_CORRECTION":(),"APPROVE":()}
                        if a not in allowed_fields:raise PermissionError("Action not permitted.")
                        details={k:fields.get(k,"") for k in allowed_fields[a]}
                        self.access.act(s["auth"],tid,a,self.now(),**details)
                    return redirect(path)
                return view(self.ticket_page(s,u,tid))
            except PermissionError:return view(page("Forbidden","<h1>Action not authorized.</h1><p><a href='/dashboard'>Back</a></p>",s,u),403)
            except (ValueError,ArithmeticError) as ex:return view(self.ticket_page(s,u,tid,"Invalid workflow data or state."),400)
        return view(page("Not found","<h1>Not found.</h1>",s,u),404)

def handler(portal):
    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):self.handle_request("GET")
        def do_POST(self):self.handle_request("POST")
        def log_message(self,fmt,*args):pass  # No credentials or OTPs in request logs.
        def handle_request(self,method):
            path=urlparse(self.path).path
            if len(path)>512:self.send_error(414);return
            fields={}
            if method=="POST":
                try:n=int(self.headers.get("Content-Length","0"))
                except ValueError:self.send_error(400);return
                if n<0 or n>16384:self.send_error(413);return
                if not self.headers.get("Content-Type","").startswith("application/x-www-form-urlencoded"):
                    self.send_error(415);return
                try:fields={k:v[-1] for k,v in parse_qs(self.rfile.read(n).decode(),keep_blank_values=True,max_num_fields=24).items()}
                except (ValueError,UnicodeError):self.send_error(400);return
            sid,s=portal.from_cookie(self.headers.get("Cookie"))
            status,body,sid,location=portal.dispatch(method,path,fields,sid,s,self.client_address[0])
            self.send_response(status)
            self.send_header("Content-Type","text/html; charset=utf-8")
            self.send_header("Cache-Control","no-store")
            self.send_header("X-Content-Type-Options","nosniff")
            self.send_header("X-Frame-Options","DENY")
            self.send_header("Content-Security-Policy","default-src 'none'; style-src 'unsafe-inline'; form-action 'self'; base-uri 'none'; frame-ancestors 'none'")
            self.send_header("Referrer-Policy","no-referrer")
            self.send_header("Set-Cookie",f"recon_sid={sid}; Path=/; HttpOnly; SameSite=Strict; Max-Age=3600")
            if location:self.send_header("Location",location)
            b=body.encode();self.send_header("Content-Length",str(len(b)));self.end_headers();self.wfile.write(b)
    return Handler

def create_portal(db_path,outbox):
    fresh=not Path(db_path).exists()
    if fresh:
        store,now=demo_store(db_path,anchor=datetime.now(timezone.utc)-timedelta(hours=2))
        # Clear synthetic investigator identities: keep evidence/history as demo records.
        # Ticket owner is the operations queue; demonstration roles use corporate usernames.
    else:store=TicketStore(db_path)
    access=AccessService(store)
    enrollment=Onboarding(store,access,LocalOutbox(outbox))
    enrollment.seed_roster(ROOT/"data"/"employees.csv")
    return Portal(store,access,enrollment)

if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port",type=int,default=8000)
    parser.add_argument("--instance",type=Path,default=ROOT/"instance")
    args=parser.parse_args();args.instance.mkdir(mode=0o700,parents=True,exist_ok=True)
    app=create_portal(args.instance/"recon.db",args.instance/"outbox")
    server=HTTPServer(("127.0.0.1",args.port),handler(app))
    print(f"ReconOps local demo: http://127.0.0.1:{server.server_port}\nSimulated email files: {args.instance/'outbox'}",flush=True)
    try:server.serve_forever()
    except KeyboardInterrupt:pass
    finally:server.server_close()
