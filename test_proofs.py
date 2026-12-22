from pathlib import Path
import tempfile
import unittest
from dashboard import demo_store,build_metrics
from access import AccessService
# Real PNG test fixture: 1x1 transparent image, synthetic only.
import base64
PNG=base64.b64decode("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVQIHWP4z8DwHwAFgAI/ScLttAAAAABJRU5ErkJggg==")

class ProofTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.store,self.now=demo_store(Path(self.tmp.name)/"test.db")
        self.access=AccessService(self.store)
        self.password="fictional-proof-password"
        for name,role,account in (("Analyst","FUND_ANALYST","F001"),("Supervisor","SUPERVISOR","F001"),("Other","FUND_ANALYST","F002")):
            self.access.provision_demo_user(name,self.password,role,account)
        self.tokens={n:self.access.login(n,self.password) for n in ("Analyst","Supervisor","Other")}
        self.tid=next(r["ticket_id"] for r in self.store.snapshot() if r["status"]=="PENDING_APPROVAL")

    def test_attachment_read_and_audit(self):
        pid=self.access.attach_proof(self.tokens["Analyst"],self.tid,"../proof.png",PNG,self.now)
        out=self.access.read_proof(self.tokens["Supervisor"],pid)
        self.assertEqual(out["filename"],"proof.png")
        self.assertEqual(out["content"],PNG)
        self.assertEqual(self.store.history(self.tid)[-1]["kind"],"PROOF_ATTACHED")
        self.assertEqual(build_metrics(self.store,self.now)["stale"],2)

    def test_scope_and_type(self):
        with self.assertRaises(PermissionError):
            self.access.attach_proof(self.tokens["Supervisor"],self.tid,"proof.png",PNG,self.now)
        with self.assertRaises(ValueError):
            self.access.attach_proof(self.tokens["Analyst"],self.tid,"bad.svg",b"<svg/>",self.now)
        pid=self.access.attach_proof(self.tokens["Analyst"],self.tid,"proof.png",PNG,self.now)
        with self.assertRaises(PermissionError):self.access.read_proof(self.tokens["Other"],pid)

    def test_waiting_timeline(self):
        row=next(r for r in build_metrics(self.store,self.now)["rows"] if r["ticket_id"]==self.tid)
        states=[step["state"] for step in row["workflow"]]
        self.assertEqual(states,["COMPLETE"]*4+["WAITING"]+["NOT_STARTED"]*4)
        self.assertEqual(row["workflow"][4]["label"],"Supervisor approval")

if __name__=="__main__":unittest.main()
