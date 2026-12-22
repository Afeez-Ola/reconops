import copy
import unittest
from pathlib import Path
from reconcile import read_trades, reconcile

class ReconciliationTests(unittest.TestCase):
    def setUp(self):
        self.fund, self.custodian, self.broker = [read_trades(Path(__file__).parent / "data" / f"{n}.csv") for n in ("fund", "custodian", "broker")]

    def test_base_cases(self):
        before = copy.deepcopy((self.fund, self.custodian, self.broker))
        records = reconcile(self.fund, self.custodian, self.broker)
        by_status = {r["status"]: r for r in records}
        self.assertEqual(len(records), 5)
        self.assertEqual(set(by_status), {"MATCHED", "QUANTITY_MISMATCH", "MISSING_AT_CUSTODIAN", "MISSING_AT_FUND", "ID_MAPPING_CANDIDATE"})
        self.assertEqual(by_status["MATCHED"]["fund_id"], "101")
        mismatch = by_status["QUANTITY_MISMATCH"]
        self.assertEqual(mismatch["proposed_correction"], {"target":"fund", "field":"quantity", "from":"200", "to":"180"})
        self.assertFalse(mismatch["applied"])
        self.assertEqual(by_status["ID_MAPPING_CANDIDATE"]["custodian_id"], "C905")
        self.assertEqual(before, (self.fund, self.custodian, self.broker))

    def test_no_broker_evidence(self):
        rows = reconcile(self.fund, self.custodian, [])
        mismatch = next(r for r in rows if r["status"] == "QUANTITY_MISMATCH")
        self.assertIsNone(mismatch["proposed_correction"])

    def test_conflicting_broker_evidence(self):
        b = copy.deepcopy(self.broker[1])
        b["quantity"] = "190"
        rows = reconcile(self.fund, self.custodian, self.broker + [b])
        mismatch = next(r for r in rows if r["status"] == "QUANTITY_MISMATCH")
        self.assertIsNone(mismatch["proposed_correction"])

    def test_duplicate_trade_id_fails_closed(self):
        with self.assertRaisesRegex(ValueError, "duplicate"):
            reconcile(self.fund + [self.fund[0]], self.custodian, self.broker)

    def test_ambiguous_mapping_does_not_match(self):
        c = dict(self.custodian[-1], trade_id="C906")
        rows = reconcile(self.fund, self.custodian + [c], self.broker)
        self.assertFalse(any(r["status"] == "ID_MAPPING_CANDIDATE" for r in rows))
        f = next(r for r in rows if r["fund_id"] == "105")
        self.assertEqual(set(f["candidate_ids"]), {"C905","C906"})

    def test_instrument_only_not_a_match(self):
        c = dict(self.custodian[-1], execution_id="E888")
        rows = reconcile(self.fund, self.custodian[:-1]+[c], self.broker)
        self.assertFalse(any(r["status"] == "ID_MAPPING_CANDIDATE" for r in rows))

if __name__ == "__main__":
    unittest.main()
