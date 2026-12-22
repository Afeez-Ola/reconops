"""Educational authenticated service boundary; not a production identity provider."""
import hashlib
import hmac
import json
import secrets
import time
from dataclasses import dataclass
from ticketing import make_ticket

ROLES={"FUND_ANALYST","SUPERVISOR","CUSTODIAN_ANALYST","AUDITOR"}
INVESTIGATION={"REQUEST_VERIFICATION","RECORD_VERIFICATION","PROPOSE_CORRECTION"}

@dataclass(frozen=True)
class User:
    username: str
    role: str
    account: str

class AccessService:
    def __init__(self,store,*,ttl_seconds=900):
        self._store=store
        self._ttl=ttl_seconds
        self._sessions={}
        if ttl_seconds<=0:
            raise ValueError("Positive session lifetime required.")
        with store.connect() as db:
            db.execute("""CREATE TABLE IF NOT EXISTS demo_users(
              username TEXT PRIMARY KEY,role TEXT NOT NULL,account TEXT NOT NULL,
              salt BLOB NOT NULL,password_hash BLOB NOT NULL,enabled INTEGER NOT NULL DEFAULT 1)""")

    @staticmethod
    def _hash(password,salt):
        return hashlib.pbkdf2_hmac("sha256",password.encode(),salt,600_000)

    def provision_demo_user(self,username,password,role,account):
        """Trusted offline bootstrap ONLY; do not expose as a client API."""
        if role not in ROLES or not username.strip() or not account.strip() or len(password)<12:
            raise ValueError("Invalid demo user provisioning.")
        salt=secrets.token_bytes(16)
        with self._store.connect() as db:
            db.execute("INSERT INTO demo_users(username,role,account,salt,password_hash) VALUES (?,?,?,?,?)",
                (username,role,account,salt,self._hash(password,salt)))

    def login(self,username,password):
        with self._store.connect() as db:
            row=db.execute("SELECT * FROM demo_users WHERE username=?",(username,)).fetchone()
        # Do a KDF even for unknown usernames. Generic denial.
        salt=row["salt"] if row else b"\0"*16
        actual=self._hash(password,salt)
        if not row or not row["enabled"] or not hmac.compare_digest(actual,row["password_hash"]):
            raise PermissionError("Invalid credentials.")
        token=secrets.token_urlsafe(32)
        self._sessions[token]=(username,time.monotonic()+self._ttl)
        return token

    def logout(self,token):
        self._sessions.pop(token,None)

    def _identify(self,token):
        entry=self._sessions.get(token)
        if not entry or time.monotonic()>=entry[1]:
            self._sessions.pop(token,None)
            raise PermissionError("Login required.")
        with self._store.connect() as db:
            row=db.execute("SELECT username,role,account,enabled FROM demo_users WHERE username=?",(entry[0],)).fetchone()
        if not row or not row["enabled"] or row["role"] not in ROLES:
            raise PermissionError("Login required.")
        return User(row["username"],row["role"],row["account"])

    def _ticket(self,user,tid):
        rows=[r for r in self._store.snapshot() if r["ticket_id"]==tid]
        if not rows or json.loads(rows[0]["payload"])["issue"]["account"]!=user.account:
            raise PermissionError("Ticket not available.")
        return rows[0]

    def list_tickets(self,token):
        user=self._identify(token)
        return [r for r in self._store.snapshot() if json.loads(r["payload"])["issue"]["account"]==user.account]

    def create_ticket(self,token,issue,fund,custodian,run_id,now,cutoff,fx):
        user=self._identify(token)
        if user.role!="FUND_ANALYST" or user.account!=issue["account"]:
            raise PermissionError("Not authorized to create this ticket.")
        t=make_ticket(issue,fund,custodian,creator=user.username,now=now,cutoff=cutoff,
                      fx=fx,assigned_owner=user.username)
        return self._store.observe_break(t,run_id,now)

    def history(self,token,tid):
        user=self._identify(token)
        self._ticket(user,tid)
        return self._store.history(tid)

    def act(self,token,tid,action,at,**details):
        user=self._identify(token)
        row=self._ticket(user,tid)
        owner=json.loads(row["payload"])["owner"]
        allowed=(user.role=="FUND_ANALYST" and action in INVESTIGATION and
                 owner in (user.username,"Operations queue")) or (user.role=="SUPERVISOR" and action=="APPROVE")
        if not allowed:
            raise PermissionError("Role or assignment does not allow this action.")
        # Caller cannot set actor or override role; identity comes from session.
        if {"actor","role","username"} & details.keys():
            raise PermissionError("Identity is established by the login session.")
        return self._store.analyst_action(tid,action,user.username,at,**details)

    def attach_proof(self,token,tid,filename,content,at):
        user=self._identify(token)
        row=self._ticket(user,tid)
        owner=json.loads(row["payload"])["owner"]
        allowed=user.role=="CUSTODIAN_ANALYST" or (user.role=="FUND_ANALYST" and owner in (user.username,"Operations queue"))
        if not allowed:raise PermissionError("Role or assignment cannot attach proof.")
        return self._store.attach_proof(tid,user.username,filename,content,at)

    def list_proofs(self,token,tid):
        user=self._identify(token);self._ticket(user,tid)
        return self._store.list_proofs(tid)
    def read_proof(self,token,pid):
        user=self._identify(token);proof=self._store.read_proof(pid)
        if not proof:raise PermissionError("Proof not available.")
        self._ticket(user,proof["ticket_id"])
        return proof

    def daily_report(self,token,now):
        from knowledge import daily_report
        user=self._identify(token)
        if user.role!="SUPERVISOR":raise PermissionError("Supervisor report access required.")
        return daily_report(self._store,now,account=user.account)
    def knowledge_book(self,token,query=""):
        from knowledge import knowledge_book
        user=self._identify(token)
        return knowledge_book(self._store,account=user.account,query=query)

    def confirm_closure(self,token,tid,reference,run_id,at):
        user=self._identify(token)
        self._ticket(user,tid)
        sides={"FUND_ANALYST":"fund","CUSTODIAN_ANALYST":"custodian"}
        if user.role not in sides:
            raise PermissionError("Role cannot confirm this side.")
        self._store.confirm_closure(tid,sides[user.role],user.username,reference,run_id,at)
