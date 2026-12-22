"""Simulated preapproved employee onboarding. All roster records are fictional."""
import csv
import hashlib
import hmac
import json
import os
import re
import secrets
import time
import unicodedata
from pathlib import Path
from access import ROLES, AccessService

DOMAIN="recon.example"       # reserved fictional domain; not a mailbox service
SCHEMA="""
CREATE TABLE IF NOT EXISTS employees(
 employee_id TEXT PRIMARY KEY,first_name TEXT NOT NULL,last_name TEXT NOT NULL,
 contact TEXT UNIQUE NOT NULL,role TEXT NOT NULL,account TEXT NOT NULL,
 corporate_email TEXT UNIQUE,enabled INTEGER NOT NULL DEFAULT 1);
CREATE TABLE IF NOT EXISTS challenges(
 challenge_id TEXT PRIMARY KEY,employee_id TEXT NOT NULL REFERENCES employees(employee_id),
 digest TEXT NOT NULL,expires REAL NOT NULL,attempts INTEGER NOT NULL DEFAULT 0,used INTEGER NOT NULL DEFAULT 0);
CREATE TABLE IF NOT EXISTS identity_events(
 id INTEGER PRIMARY KEY,employee_id TEXT NOT NULL,kind TEXT NOT NULL,at REAL NOT NULL,
 detail TEXT NOT NULL);
CREATE TRIGGER IF NOT EXISTS identity_events_no_update
 BEFORE UPDATE ON identity_events BEGIN SELECT RAISE(ABORT,'identity events append-only'); END;
CREATE TRIGGER IF NOT EXISTS identity_events_no_delete
 BEFORE DELETE ON identity_events BEGIN SELECT RAISE(ABORT,'identity events append-only'); END;
"""

class LocalOutbox:
    """File-based, operator-only simulation. No external email is sent."""
    def __init__(self,path):
        self.path=Path(path)
        self.path.mkdir(mode=0o700,parents=True,exist_ok=True)
        self.path.chmod(0o700)
    def deliver(self,to,subject,body):
        file=self.path/(f"{time.time_ns()}-{secrets.token_hex(4)}.json")
        fd=os.open(file,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600)
        with os.fdopen(fd,"w",encoding="utf-8") as f:
            json.dump({"to":to,"subject":subject,"body":body},f,indent=2)

def normalized_name(value):
    return " ".join(unicodedata.normalize("NFKC",value).split()).casefold()

def email_slug(name):
    value=unicodedata.normalize("NFKD",name).encode("ascii","ignore").decode().lower()
    return re.sub("[^a-z0-9]+",".",value).strip(".") or "employee"

class Onboarding:
    def __init__(self,store,access,outbox,pepper=None,clock=time.time):
        self.store,self.access,self.outbox=store,access,outbox
        self.pepper=pepper or secrets.token_bytes(32)
        self.clock=clock
        with store.connect() as db: db.executescript(SCHEMA)

    def seed_roster(self,path):
        """Trusted controlled fixture import; unchanged existing employees only."""
        with open(path,newline="",encoding="utf-8") as f: rows=list(csv.DictReader(f))
        with self.store.connect() as db:
            for r in rows:
                if r["role"] not in ROLES: raise ValueError("Invalid employee role")
                values=(r["employee_id"],r["first_name"],r["last_name"],r["verified_contact"].lower(),r["role"],r["account"])
                db.execute("INSERT OR IGNORE INTO employees(employee_id,first_name,last_name,contact,role,account) VALUES (?,?,?,?,?,?)",values)
                existing=db.execute("SELECT employee_id,first_name,last_name,contact,role,account FROM employees WHERE employee_id=?",(values[0],)).fetchone()
                if not existing or tuple(existing)!=values:
                    raise ValueError("Roster changed; controlled HR review needed.")
    def _digest(self,cid,code):
        return hmac.new(self.pepper,(cid+":"+code).encode(),hashlib.sha256).hexdigest()

    def request_code(self,employee_id,first,last,email):
        # Existence/role/enrollment not disclosed in the web response.
        cid=secrets.token_urlsafe(24)
        with self.store.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            row=db.execute("SELECT * FROM employees WHERE employee_id=?",(employee_id.strip().upper(),)).fetchone()
            match=(row and row["enabled"] and not row["corporate_email"]
                   and normalized_name(first)==normalized_name(row["first_name"])
                   and normalized_name(last)==normalized_name(row["last_name"])
                   and email.strip().casefold()==row["contact"].casefold())
            if not match: return cid
            # At most three verification emails per roster entry in 15 minutes.
            recent=db.execute("SELECT COUNT(*) FROM challenges WHERE employee_id=? AND expires>?",(row["employee_id"],self.clock())).fetchone()[0]
            if recent>=3: return cid
            code=f"{secrets.randbelow(100_000_000):08d}"
            db.execute("UPDATE challenges SET used=1 WHERE employee_id=? AND used=0",(row["employee_id"],))
            db.execute("INSERT INTO challenges(challenge_id,employee_id,digest,expires) VALUES (?,?,?,?)",
                       (cid,row["employee_id"],self._digest(cid,code),self.clock()+900))
            contact=row["contact"]
        self.outbox.deliver(contact,"ReconOps verification code",
             f"Your fictional activation code is {code}. It expires in 15 minutes. This is a local demo message.")
        return cid

    def activate(self,cid,code,password):
        if not (12<=len(password)<=128):
            raise ValueError("Choose a password with 12–128 characters.")
        if not re.fullmatch(r"[0-9]{8}",code): raise ValueError("Enter the eight-digit code.")
        error=None
        alias=None
        with self.store.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            r=db.execute("""SELECT c.*,e.first_name,e.last_name,e.enabled,e.corporate_email,e.role,e.account,e.contact
                         FROM challenges c JOIN employees e USING(employee_id) WHERE challenge_id=?""",(cid,)).fetchone()
            if not r or r["used"] or r["expires"]<=self.clock() or r["attempts"]>=5 or not r["enabled"] or r["corporate_email"]:
                error="Invalid or expired activation code."
            else:
                db.execute("UPDATE challenges SET attempts=attempts+1 WHERE challenge_id=?",(cid,))
                if not hmac.compare_digest(r["digest"],self._digest(cid,code)):
                    error="Invalid or expired activation code."
                else:
                    base=email_slug(r["first_name"])+"."+email_slug(r["last_name"])
                    alias=base+"@"+DOMAIN
                    i=1
                    while db.execute("SELECT 1 FROM demo_users WHERE username=?",(alias,)).fetchone():
                        i+=1
                        alias=f"{base}.{i}@{DOMAIN}"
                    salt=secrets.token_bytes(16)
                    # Directory is authoritative; no role or account from submitted form.
                    db.execute("INSERT INTO demo_users(username,role,account,salt,password_hash) VALUES (?,?,?,?,?)",
                        (alias,r["role"],r["account"],salt,AccessService._hash(password,salt)))
                    db.execute("UPDATE employees SET corporate_email=? WHERE employee_id=?",(alias,r["employee_id"]))
                    db.execute("UPDATE challenges SET used=1 WHERE employee_id=?",(r["employee_id"],))
                    db.execute("INSERT INTO identity_events(employee_id,kind,at,detail) VALUES (?,?,?,?)",
                         (r["employee_id"],"ACCOUNT_PROVISIONED",self.clock(),json.dumps({"alias":alias,"role":r["role"],"account":r["account"]})))
                    contact=r["contact"]
        if error: raise ValueError(error)
        self.outbox.deliver(contact,"ReconOps account provisioned",
             f"Your fictional corporate username is {alias}. Sign in using the password you selected; no password is emailed.")
        return alias

    def validate_employee_session(self,user):
        # A roster change or disabled employee cannot keep using an active session.
        with self.store.connect() as db:
            r=db.execute("SELECT * FROM employees WHERE corporate_email=?",(user.username,)).fetchone()
        if not r or not r["enabled"] or r["role"]!=user.role or r["account"]!=user.account:
            raise PermissionError("Employee access unavailable.")
