import copy
import unittest
from datetime import datetime,timedelta
from intelligence import (correlate,triage,compare_correspondence,retrieve_cases,
    validate_proposal,prevention,demo_intelligence)

class IntelligenceTests(unittest.TestCase):
    def setUp(self):
        self.d=demo_intelligence()
        self.docs=self.d["documents"]
    def test_group_and_exposure(self):
        p=self.d["parents"][0]
        self.assertEqual(len(p["children"]),50)
        self.assertEqual(p["indicative_exposure_eur"],"500000")
        self.assertEqual(len(set(p["child_deadlines"].values())),50)
        self.assertEqual(p["status"],"SUSPECTED_COMMON_CAUSE")
        self.assertEqual(self.d["investigation"]["conclusion"],"UNCONFIRMED")
    def test_scope_and_window(self):
        r={"account":"A","custodian":"C","category":"Q","status":"OPEN",
           "detected":"2026-01-01T10:00:00+00:00","deadline":"2026-01-01T10:30:00+00:00",
           "ticket_id":"1","execution":"E","exposure_eur":"10"}
        other=dict(r,ticket_id="2",account="B")
        late=dict(r,ticket_id="3",detected="2026-01-01T10:11:00+00:00")
        self.assertEqual(correlate([r,other,late],minimum=2),[])
        same=dict(r,ticket_id="4")
        self.assertEqual(correlate([r,r,same],minimum=2)[0]["indicative_exposure_eur"],"10")
        self.assertEqual(correlate([r,r],minimum=2),[])
    def test_prediction_orders_external(self):
        a,b=self.d["triage"]
        self.assertTrue(a["external"])
        self.assertEqual((a["median_minutes"],b["median_minutes"]),(45,5))
        self.assertEqual((a["historical_breach_fraction"],b["historical_breach_fraction"]),(1,0))
    def test_unknown_history(self):
        self.assertIsNone(triage([{"ticket_id":"X","external":True,"remaining_minutes":30,"history_minutes":[],"exposure_eur":"0"}])[0]["median_minutes"])
    def test_conflict_and_clarification(self):
        r=self.d["correspondence"]
        self.assertEqual(r["status"],"CONFLICT")
        self.assertIn("EMAIL-001: 180",r["draft"])
        self.assertIn("REPORT-001: 190",r["draft"])
    def test_ambiguous_evidence_holds(self):
        docs=copy.deepcopy(self.docs)
        docs[0]["text"]+="\nQuantity: 200"
        self.assertEqual(compare_correspondence(docs,"TRAINING-A","EX-001")["status"],"MISSING_OR_AMBIGUOUS")
        self.assertEqual(validate_proposal(190,docs,"TRAINING-A","EX-001")["state"],"BLOCKED")
    def test_validator_blocks_even_when_right_proposal_conflicts(self):
        self.assertEqual(validate_proposal(180,self.docs,"TRAINING-A","EX-001")["state"],"BLOCKED")
        self.assertEqual(validate_proposal(190,self.docs,"TRAINING-A","EX-001")["state"],"BLOCKED")
        docs=copy.deepcopy(self.docs);docs[1]["text"]=docs[1]["text"].replace("180","190")
        self.assertEqual(validate_proposal(190,docs,"TRAINING-A","EX-001")["state"],"READY_FOR_HUMAN_REVIEW")
        self.assertEqual(validate_proposal(190,[docs[0]],"TRAINING-A","EX-001")["state"],"BLOCKED")
    def test_kb_filters_unverified_and_other_accounts(self):
        self.assertEqual([x["case_id"] for x in self.d["knowledge"]],["KB-001"])
        self.assertIn("cause",self.d["knowledge"][0]["differences_or_unknown"])
        self.assertEqual(retrieve_cases({"account":"A","category":"Q"},[{"account":"B","category":"Q","status":"VERIFIED_CLOSED_CASE"}]),[])
    def test_normalize_by_transaction_volume(self):
        a,b,c=self.d["prevention"]
        self.assertEqual(a["share_of_breaks"],.4)
        self.assertLess(a["break_rate"],b["break_rate"])
        self.assertLess(a["rate_change_pp"],0)
        self.assertIsNone(c["previous_rate"])
    def test_zero_volume_is_unknown(self):
        r=prevention([{"custodian":"A","breaks":0,"transactions":0}])[0]
        self.assertIsNone(r["break_rate"]);self.assertIsNone(r["share_of_breaks"])
