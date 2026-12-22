import json
import sqlite3
import tempfile
import unittest
from datetime import timedelta
from pathlib import Path
from dashboard import demo_store
from access import AccessService

class AccessTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp=tempfile.TemporaryDirectory()
        cls.store,cls.now=demo_store(Path(cls.tmp.name)/"test.db")
        cls.svc=AccessService(cls.store)
        cls.secret="fictional-test-only"
        for name,role,account in (("Analyst-A","FUND_ANALYST","F001"),
            ("Reviewer-B","SUPERVISOR","F001"),("Observer","AUDITOR","F001"),
            ("External","CUSTODIAN_ANALYST","F999")):
            cls.svc.provision_demo_user(name,cls.secret,role,account)
        cls.tokens={n:cls.svc.login(n,cls.secret) for n in ("Analyst-A","Reviewer-B","Observer","External")}
        cls.tid=next(r["ticket_id"] for r in cls.store.snapshot() if json.loads(r["payload"])["issue"]["fund_id"]=="102")
    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def test_bad_password_denied(self):
        with self.assertRaises(PermissionError):
            self.svc.login("Reviewer-B","wrong")
    def test_analyst_cannot_approve(self):
        with self.assertRaises(PermissionError):
            self.svc.act(self.tokens["Analyst-A"],self.tid,"APPROVE",self.now)
    def test_auditor_read_only(self):
        self.assertEqual(len(self.svc.list_tickets(self.tokens["Observer"])),4)
        with self.assertRaises(PermissionError):
            self.svc.act(self.tokens["Observer"],self.tid,"APPROVE",self.now)
    def test_account_scope(self):
        self.assertEqual(self.svc.list_tickets(self.tokens["External"]),[])
        with self.assertRaises(PermissionError):
            self.svc.history(self.tokens["External"],self.tid)
    def test_impersonation_denied(self):
        with self.assertRaises(PermissionError):
            self.svc.act(self.tokens["Analyst-A"],self.tid,"REQUEST_VERIFICATION",self.now,actor="Reviewer-B")
    def test_logout_revokes_token(self):
        temporary=self.svc.login("Observer",self.secret)
        self.svc.logout(temporary)
        with self.assertRaises(PermissionError):
            self.svc.list_tickets(temporary)
    def test_supervisor_approval_then_no_edit_or_delete(self):
        approved=self.svc.act(self.tokens["Reviewer-B"],self.tid,"APPROVE",self.now)
        self.assertEqual(approved["proposal"]["approved_by"],"Reviewer-B")
        events=self.svc.history(self.tokens["Observer"],self.tid)
        self.assertEqual(events[-1]["kind"],"APPROVE")
        with self.assertRaises(sqlite3.IntegrityError):
            with self.store.connect() as db:
                db.execute("UPDATE events SET actor='forged' WHERE event_id=?",(events[-1]["event_id"],))
        with self.assertRaises(sqlite3.IntegrityError):
            with self.store.connect() as db:
                db.execute("DELETE FROM events WHERE event_id=?",(events[-1]["event_id"],))
        with self.assertRaises(sqlite3.IntegrityError):
            with self.store.connect() as db:
                e=events[-1]
                db.execute("INSERT OR REPLACE INTO events(event_id,ticket_id,at,kind,actor,detail) VALUES (?,?,?,?,?,?)",
                    (e["event_id"],e["ticket_id"],e["at"],e["kind"],"forged",e["detail"]))
        self.assertEqual(self.svc.history(self.tokens["Observer"],self.tid),events)
if __name__=="__main__":
    unittest.main()
