import unittest
from datetime import datetime,timedelta,timezone
from decimal import Decimal
from ticketing import classify,demo,make_ticket,transition,FX
from reconcile import read_trades,reconcile
from pathlib import Path

class TicketTests(unittest.TestCase):
    def setUp(self):
        self.now=datetime(2026,12,22,10,tzinfo=timezone.utc)
        self.cutoff=self.now+timedelta(hours=36)
        data=Path(__file__).parent/"data"
        self.f,self.c,self.b=[read_trades(data/f"{n}.csv") for n in ("fund","custodian","broker")]
        self.r=next(r for r in reconcile(self.f,self.c,self.b) if r["status"]=="QUANTITY_MISMATCH")
        self.ticket=make_ticket(self.r,self.f,self.c,creator="engine",now=self.now,cutoff=self.cutoff,fx=FX)
    def test_amount_bounds(self):
        for amount,priority in (("999.99","LOW"),("1000","MEDIUM"),("99999.99","MEDIUM"),("100000","HIGH")):
            self.assertEqual(classify(Decimal(amount),self.now,self.cutoff)["priority"],priority)
    def test_urgent_small_break_and_cutoff(self):
        cutoff=self.now+timedelta(minutes=30)
        t=classify(Decimal("500"),self.now,cutoff)
        self.assertEqual(t["priority"],"HIGH")
        self.assertEqual(t["deadline"],cutoff.isoformat())
    def test_unknown_exposure_is_escalated(self):
        self.assertEqual(classify(None,self.now,self.cutoff)["priority"],"HIGH")
    def test_expired_cutoff(self):
        self.assertTrue(classify(Decimal("10"),self.now,self.now-timedelta(minutes=1))["overdue"])
    def test_fx_and_no_source_changes(self):
        self.assertEqual(Decimal(self.ticket["exposure_eur"]),Decimal("8100"))
        self.assertFalse(self.ticket["source_records_modified"])
    def test_approval_workflow(self):
        demo_ticket=next(t for t in demo()["tickets"] if t["issue"]["fund_id"]=="102")
        self.assertEqual(demo_ticket["status"],"APPROVED_FOR_CORRECTION")
        self.assertEqual(len(demo_ticket["history"]),5)
        self.assertEqual([c["to"] for c in demo_ticket["proposal"]["corrections"]],["190","190"])
        self.assertFalse(demo_ticket["source_records_modified"])
        self.assertTrue(demo_ticket["proposal"]["corrections"][1]["external_request_only"])
    def test_unverified_cannot_approve(self):
        with self.assertRaises(ValueError):
            transition(self.ticket,"APPROVE","reviewer",self.now)
    def test_disagreeing_verification_blocks_proposal(self):
        t=transition(self.ticket,"REQUEST_VERIFICATION","analyst",self.now,request="Draft")
        t=transition(t,"RECORD_VERIFICATION","analyst",self.now,broker_reference="B",
                     broker_quantity="190",custodian_response_reference="C",
                     custodian_confirmed_quantity="180")
        self.assertEqual(t["status"],"AWAITING_VERIFICATION")
        with self.assertRaises(ValueError):
            transition(t,"PROPOSE_CORRECTION","analyst",self.now)
    def test_self_approval_blocked(self):
        t=transition(self.ticket,"REQUEST_VERIFICATION","analyst",self.now,request="Draft")
        t=transition(t,"RECORD_VERIFICATION","analyst",self.now,broker_reference="B",
                     broker_quantity="190",custodian_response_reference="C",
                     custodian_confirmed_quantity="190")
        t=transition(t,"PROPOSE_CORRECTION","analyst",self.now)
        with self.assertRaisesRegex(ValueError,"Independent"):
            transition(t,"APPROVE","analyst",self.now)
if __name__=="__main__":
    unittest.main()
