import concurrent.futures
import tempfile
import unittest
from datetime import datetime,timedelta,timezone
from pathlib import Path
from reconcile import read_trades,reconcile
from ticketing import make_ticket,FX
from ticket_store import TicketStore

class StoreTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.store=TicketStore(Path(self.tmp.name)/"test.db")
        data=Path(__file__).parent/"data"
        self.f,self.c,self.b=[read_trades(data/f"{n}.csv") for n in ("fund","custodian","broker")]
        self.issue=next(r for r in reconcile(self.f,self.c,self.b) if r["status"]=="QUANTITY_MISMATCH")
        correction=[dict(r,quantity="180") if r["trade_id"]=="102" else r for r in self.f]
        self.match=next(r for r in reconcile(correction,self.c,self.b) if r["fund_id"]=="102")
        self.now=datetime(2026,12,22,10,tzinfo=timezone.utc)
        self.later=self.now+timedelta(days=1)
        self.cutoff=self.now+timedelta(days=2)
    def ticket(self,now):
        return make_ticket(self.issue,self.f,self.c,creator="engine",now=now,cutoff=self.cutoff,fx=FX)
    def open(self):
        return self.store.observe_break(self.ticket(self.now),"run-1",self.now)
    def pending(self):
        tid=self.open()
        self.store.observe_match(tid,self.match,"run-2",self.later)
        return tid
    def test_retry_and_concurrent_runs(self):
        t=self.ticket(self.now)
        with concurrent.futures.ThreadPoolExecutor(max_workers=8) as pool:
            ids=list(pool.map(lambda i:self.store.observe_break(t,f"run-{i%2}",self.now),range(16)))
        self.assertEqual(len(set(ids)),1)
        self.assertEqual(len(self.store.snapshot()),1)
        self.assertEqual(len(self.store.history(ids[0])),2)
    def test_sla_not_reset(self):
        tid=self.open()
        self.assertEqual(self.store.observe_break(self.ticket(self.later),"run-2",self.later),tid)
        import json
        p=json.loads(self.store.snapshot()[0]["payload"])
        self.assertEqual(p["deadline"],self.ticket(self.now)["deadline"])
        self.assertTrue(p["overdue"])
    def test_two_confirmations(self):
        tid=self.pending()
        self.store.confirm_closure(tid,"fund","A","ref1","run-2",self.later)
        self.assertEqual(self.store.snapshot()[0]["status"],"PENDING_CLOSURE")
        self.store.confirm_closure(tid,"custodian","B","ref2","run-2",self.later)
        self.assertEqual(self.store.snapshot()[0]["status"],"CLOSED")
        # A later recurrence is a separate episode.
        self.assertNotEqual(self.store.observe_break(self.ticket(self.later+timedelta(hours=1)),"run-3",self.later+timedelta(hours=1)),tid)
    def test_reappearing_break_invalidates_confirmation(self):
        tid=self.pending()
        self.store.confirm_closure(tid,"fund","A","ref1","run-2",self.later)
        at=self.later+timedelta(minutes=1)
        self.store.observe_break(self.ticket(at),"run-3",at)
        row=self.store.snapshot()[0]
        self.assertEqual(row["status"],"OPEN")
        self.assertIsNone(row["fund_confirmation"])
        with self.assertRaises(ValueError):
            self.store.confirm_closure(tid,"custodian","B","ref2","run-2",at)
    def test_wrong_trade_does_not_close(self):
        tid=self.open()
        with self.assertRaises(ValueError):
            self.store.observe_match(tid,dict(self.match,fund_id="101"),"run-2",self.later)
    def test_same_analyst_cannot_confirm_both(self):
        tid=self.pending()
        self.store.confirm_closure(tid,"fund","A","ref1","run-2",self.later)
        with self.assertRaises(ValueError):
            self.store.confirm_closure(tid,"custodian","A","ref2","run-2",self.later)
    def test_stale_match_rejected(self):
        tid=self.open()
        with self.assertRaises(ValueError):
            self.store.observe_match(tid,self.match,"run-2",self.now)

if __name__=="__main__":
    unittest.main()
