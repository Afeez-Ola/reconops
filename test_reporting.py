from pathlib import Path
import tempfile
import unittest
from dashboard import demo_store
from access import AccessService
from knowledge import daily_report,report_csv,knowledge_book
from ticket_store import TicketStore,demo

class ReportingTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.store,self.now=demo_store(Path(self.tmp.name)/"test.db");self.access=AccessService(self.store)
        password="demo-report-password"
        for name,role,account in (("Analyst","FUND_ANALYST","F001"),("Supervisor","SUPERVISOR","F001"),("Other","SUPERVISOR","F002")):
            self.access.provision_demo_user(name,password,role,account)
        self.tokens={n:self.access.login(n,password) for n in ("Analyst","Supervisor","Other")}
    def test_scoped_supervisor_report(self):
        result=self.access.daily_report(self.tokens["Supervisor"],self.now)
        self.assertEqual((result["created_today"],result["closed_today"],result["active"],result["overdue"]),(4,0,4,1))
        self.assertIn(b"REC-555BA4EB9D6FC192",report_csv(result))
        self.assertEqual(self.access.daily_report(self.tokens["Other"],self.now)["active"],0)
        with self.assertRaises(PermissionError):self.access.daily_report(self.tokens["Analyst"],self.now)
    def test_case_search_and_scope(self):
        docs=self.access.knowledge_book(self.tokens["Analyst"],"quantity mismatch")
        self.assertTrue(any(x["kind"]=="PLAYBOOK" for x in docs))
        self.assertTrue(any(x["kind"]=="CASE" and x["status"]=="INVESTIGATION_ONLY" for x in docs))
        self.assertFalse(any(x["kind"]=="CASE" for x in self.access.knowledge_book(self.tokens["Other"])))
    def test_closed_case_is_generated_from_dual_confirmation(self):
        path=Path(self.tmp.name)/"closed.db";demo(path)
        case=next(x for x in knowledge_book(TicketStore(path),account="F001") if x["kind"]=="CASE")
        self.assertEqual(case["status"],"VERIFIED_CLOSED_CASE")
        self.assertTrue(any("Confirmed Custodian" in s for s in case["steps"]))
if __name__=="__main__":unittest.main()
