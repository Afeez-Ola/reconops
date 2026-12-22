from datetime import datetime,timezone
import json
from pathlib import Path
import tempfile
import unittest
from dashboard import demo_store
from access import AccessService
from onboarding import Onboarding
from portal import Portal
from test_onboarding import MemoryOutbox

class PortalTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.store,self.now=demo_store(Path(self.tmp.name)/"test.db")
        self.access=AccessService(self.store);self.mail=MemoryOutbox()
        self.enrollment=Onboarding(self.store,self.access,self.mail)
        self.enrollment.seed_roster(Path(__file__).parent/"data"/"employees.csv")
        self.app=Portal(self.store,self.access,self.enrollment,now=lambda:self.now)
        self.sid,self.session=self.app.new_session()
        self.password="fictional-test-password"
    def call(self,method,path,fields=None,csrf=True):
        fields=dict(fields or {})
        if method=="POST" and csrf:fields["csrf"]=self.session["csrf"]
        status,body,sid,location=self.app.dispatch(method,path,fields,self.sid,self.session,"test")
        self.sid=sid;self.session=self.app.sessions[sid]
        return status,body,location
    def enroll(self,employee="EMP-001",first="Ava",last="Morgan",email="ava.morgan@example.test"):
        status,_,loc=self.call("POST","/onboard",{"employee_id":employee,"first":first,"last":last,"contact":email,"role":"SUPERVISOR"})
        self.assertEqual((status,loc),(303,"/activate"))
        status,body,_=self.call("POST","/activate",{"code":self.mail.code(),"password":self.password,"role":"SUPERVISOR"})
        self.assertEqual(status,200)
        with self.store.connect() as db:return db.execute("SELECT corporate_email FROM employees WHERE employee_id=?",(employee,)).fetchone()[0]
    def login(self,alias):
        before=self.sid
        status,_,loc=self.call("POST","/login",{"email":alias,"password":self.password})
        self.assertEqual((status,loc),(303,"/dashboard"))
        self.assertNotEqual(before,self.sid)
    def test_protected_dashboard_and_csrf(self):
        self.assertEqual(self.call("GET","/dashboard")[2],"/login")
        self.assertEqual(self.call("POST","/onboard",{},csrf=False)[0],403)
    def test_full_onboard_login_dashboard_and_role_override_denied(self):
        alias=self.enroll()
        self.login(alias)
        status,body,_=self.call("GET","/dashboard")
        self.assertEqual(status,200);self.assertIn("Operations dashboard",body)
        self.assertIn("Fund Analyst",body);self.assertNotIn("Supervisor",body)
        tid=next(r["ticket_id"] for r in self.store.snapshot() if r["status"]=="PENDING_APPROVAL")
        status,body,_=self.call("GET","/ticket/"+tid)
        self.assertEqual(status,200)
        self.assertNotIn("Approve proposed correction",body)
        self.assertEqual(self.call("POST","/ticket/"+tid,{"action":"APPROVE"})[0],403)
    def test_supervisor_can_approve(self):
        alias=self.enroll("EMP-002","Noah","Reed","noah.reed@example.test")
        self.login(alias)
        tid=next(r["ticket_id"] for r in self.store.snapshot() if r["status"]=="PENDING_APPROVAL")
        self.assertIn("Approve proposed correction",self.call("GET","/ticket/"+tid)[1])
        self.assertEqual(self.call("POST","/ticket/"+tid,{"action":"APPROVE"})[0],303)
        self.assertEqual(next(r for r in self.store.snapshot() if r["ticket_id"]==tid)["status"],"APPROVED_FOR_CORRECTION")
    def test_other_account_sees_no_internal_tickets(self):
        alias=self.enroll("EMP-005","Ava","Morgan","ava.morgan2@example.test");self.login(alias)
        self.assertIn("No active exceptions",self.call("GET","/dashboard")[1])
        self.assertEqual(self.call("GET","/ticket/"+self.store.snapshot()[0]["ticket_id"])[0],403)
    def test_logout_forces_login(self):
        self.login(self.enroll())
        self.call("POST","/logout")
        self.assertEqual(self.call("GET","/dashboard")[2],"/login")
if __name__=="__main__":unittest.main()
