from datetime import timedelta
import tempfile
from pathlib import Path
import unittest
from agents import setup_demo,simulate,ANALYST,SUPERVISOR
from test_proofs import PNG

class AgentTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.store,self.workflow,self.tid,self.now,self.tokens=setup_demo(Path(self.tmp.name)/"test.db")
    def t(self,n):return self.now+timedelta(minutes=n)
    def drafts(self):return self.workflow.snapshot()["drafts"]
    def approve(self,draft,role="FUND_ANALYST",minute=1):
        return self.workflow.approve(self.tokens[role],draft["draft_id"],draft["digest"],self.t(minute))
    def test_alternatives_and_no_auto_send(self):
        case=self.workflow.snapshot()["cases"][0]
        self.assertEqual(len(case["diagnoses"]),3)
        self.assertTrue(all(x["evidence_for"] and x["evidence_against"] and x["next_check"] for x in case["diagnoses"]))
        self.assertEqual(len(self.workflow.snapshot()["mail"]),0)
    def test_five_minute_reminders_and_cc_escalation(self):
        for minute in (5,5,10,15,15):self.workflow.tick(self.t(minute))
        alerts=self.workflow.snapshot()["alerts"]
        reminders=[a for a in alerts if a["kind"]=="APPROVAL_REMINDER"]
        esc=[a for a in alerts if a["kind"]=="SUPERVISOR_ESCALATION"]
        self.assertEqual(len(reminders),3);self.assertEqual(len(esc),1)
        self.assertEqual((esc[0]["recipient"],esc[0]["cc"]),(SUPERVISOR,ANALYST))
    def test_supervisor_approval_only_after_escalation(self):
        d=self.drafts()[0]
        with self.assertRaises(PermissionError):self.approve(d,"SUPERVISOR")
        self.workflow.tick(self.t(15))
        self.assertTrue(self.approve(d,"SUPERVISOR",17))
    def test_approval_hash_and_dedup(self):
        d=self.drafts()[0]
        with self.assertRaises(ValueError):self.workflow.approve(self.tokens["FUND_ANALYST"],d["draft_id"],"wrong",self.t(1))
        self.assertTrue(self.approve(d));self.assertFalse(self.approve(d));self.assertEqual(len(self.workflow.snapshot()["mail"]),1)
    def test_no_reminders_after_both_approved(self):
        for d in self.drafts():self.approve(d)
        before=len(self.workflow.snapshot()["alerts"]);self.workflow.tick(self.t(10))
        self.assertEqual(len(self.workflow.snapshot()["alerts"]),before)
    def test_cutoff_expiration(self):
        drafts=self.drafts();self.workflow.tick(self.t(30))
        self.assertTrue(all(d["status"]=="EXPIRED" for d in self.drafts()))
        self.assertFalse(self.approve(drafts[0],minute=31))
        self.assertEqual(len(self.workflow.snapshot()["mail"]),0)
    def test_reply_identity_and_evidence_no_state_advance(self):
        d=self.drafts()[0];self.approve(d)
        wrong=self.workflow.fake_mail_reply(d["draft_id"],190,self.t(3),execution_id="WRONG")
        with self.assertRaises(ValueError):self.workflow.accept_mock_reply(wrong,PNG,self.t(3))
        wrong=self.workflow.fake_mail_reply(d["draft_id"],190,self.t(3),sender="attacker@example.test")
        with self.assertRaises(ValueError):self.workflow.accept_mock_reply(wrong,PNG,self.t(3))
        good=self.workflow.fake_mail_reply(d["draft_id"],190,self.t(3))
        self.assertTrue(self.workflow.accept_mock_reply(good,PNG,self.t(3)))
        self.assertFalse(self.workflow.accept_mock_reply(good,PNG,self.t(3)))
        self.assertEqual(self.store.snapshot()[0]["status"],"OPEN")
        proof=self.store.list_proofs(self.tid)[0]
        self.assertEqual(proof["actor"],"agent:communications")
        self.assertEqual(proof["mime"],"image/png")
        self.assertEqual(self.store.read_proof(proof["proof_id"])["content"],PNG)
    def test_full_simulation(self):
        report=simulate(Path(self.tmp.name)/"demo.db",proof_renderer=lambda reply:PNG)
        self.assertTrue(all(d["status"]=="REPLY_RECORDED" for d in report["drafts"]))
        self.assertEqual(report["ticket_status"],"OPEN")
        self.assertEqual(len(report["proof_images"]),2)
        self.assertEqual(len(report["mail"]),4)
if __name__=="__main__":unittest.main()
