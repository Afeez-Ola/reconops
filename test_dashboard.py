from pathlib import Path
import tempfile
import unittest
from datetime import timedelta
from dashboard import demo_store,build_metrics,render_html

class DashboardTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.store,self.now=demo_store(Path(self.tmp.name)/"test.db")
    def test_dashboard_counts(self):
        m=build_metrics(self.store,self.now)
        self.assertEqual((m["active"],m["overdue"],m["approvals"],m["stale"]),(4,1,1,3))
        self.assertEqual(float(m["known_exposure_eur"]),55350.0)
    def test_short_cutoff_shortens_inactivity(self):
        r=next(r for r in build_metrics(self.store,self.now)["rows"] if r["fund_id"]=="102")
        self.assertEqual(r["inactivity_limit_minutes"],7.5)
        self.assertTrue(r["awaiting_approval"])
    def test_analyst_activity_not_overdue(self):
        r=next(r for r in build_metrics(self.store,self.now)["rows"] if r["fund_id"]=="103")
        self.assertEqual(r["inactive_minutes"],10)
        self.assertFalse(r["stale"])
    def test_automated_reobservations_do_not_reset(self):
        # The store's event list already includes creation and explicit analyst actions;
        # use its persisted latest payload to simulate a repeat observer.
        import json
        r=next(x for x in self.store.snapshot() if json.loads(x["payload"])["issue"]["fund_id"]=="105")
        t=json.loads(r["payload"])
        self.store.observe_break(t,"run-002",self.now-timedelta(minutes=1))
        row=next(x for x in build_metrics(self.store,self.now)["rows"] if x["fund_id"]=="105")
        self.assertEqual(row["inactive_minutes"],120)
        self.assertTrue(row["stale"])
    def test_html_embedding(self):
        html=render_html(build_metrics(self.store,self.now))
        self.assertIn("Operations dashboard",html)
        self.assertIn("Reconciliation evidence",html)
        self.assertIn("Verification and proposed resolution",html)
        self.assertNotIn("__DATA_JSON__",html)
        self.assertIn('"approvals": 1',html)
if __name__=="__main__":
    unittest.main()
