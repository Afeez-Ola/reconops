import json
import re
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from ticket_store import TicketStore
from access import AccessService
from onboarding import Onboarding,LocalOutbox,DOMAIN

class MemoryOutbox:
    def __init__(self):self.items=[]
    def deliver(self,to,subject,body):self.items.append((to,subject,body))
    def code(self):return re.search(r"\b\d{8}\b",self.items[-1][2]).group()

class OnboardingTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.store=TicketStore(Path(self.tmp.name)/"test.db")
        self.access=AccessService(self.store)
        self.mail=MemoryOutbox()
        self.now=1000
        self.service=Onboarding(self.store,self.access,self.mail,clock=lambda:self.now)
        self.service.seed_roster(Path(__file__).parent/"data"/"employees.csv")
        self.password="fictional-test-password"
    def request(self,employee="EMP-001",first="Ava",last="Morgan",email="ava.morgan@example.test"):
        return self.service.request_code(employee,first,last,email)
    def test_preapproved_role_and_alias(self):
        cid=self.request("EMP-002","Noah","Reed","noah.reed@example.test")
        alias=self.service.activate(cid,self.mail.code(),self.password)
        self.assertEqual(alias,"noah.reed@"+DOMAIN)
        user=self.access._identify(self.access.login(alias,self.password))
        self.assertEqual((user.role,user.account),("SUPERVISOR","F001"))
        self.assertNotIn(self.password,self.mail.items[-1][2])
    def test_unknown_name_or_wrong_contact_has_no_email(self):
        self.request(email="other@example.test")
        self.request(first="Different")
        self.request(employee="not-an-employee")
        self.assertEqual([],self.mail.items)
    def test_repeat_activation_blocked(self):
        cid=self.request();code=self.mail.code()
        self.service.activate(cid,code,self.password)
        with self.assertRaises(ValueError):self.service.activate(cid,code,self.password)
        self.assertEqual(len(self.mail.items),2)
    def test_five_wrong_codes_lock_challenge(self):
        cid=self.request();code=self.mail.code();wrong="00000000" if code!="00000000" else "11111111"
        for _ in range(5):
            with self.assertRaises(ValueError):self.service.activate(cid,wrong,self.password)
        with self.assertRaises(ValueError):self.service.activate(cid,code,self.password)
    def test_expired_code_denied(self):
        cid=self.request();code=self.mail.code();self.now+=901
        with self.assertRaises(ValueError):self.service.activate(cid,code,self.password)
    def test_duplicate_names_get_distinct_scoped_aliases(self):
        cid=self.request()
        a=self.service.activate(cid,self.mail.code(),self.password)
        cid=self.request("EMP-005","Ava","Morgan","ava.morgan2@example.test")
        b=self.service.activate(cid,self.mail.code(),self.password)
        self.assertNotEqual(a,b)
        self.assertEqual(self.access._identify(self.access.login(b,self.password)).account,"F002")
    def test_password_not_plaintext_in_database(self):
        cid=self.request();alias=self.service.activate(cid,self.mail.code(),self.password)
        with self.store.connect() as db:
            row=db.execute("SELECT salt,password_hash FROM demo_users WHERE username=?",(alias,)).fetchone()
        self.assertEqual(len(row["salt"]),16);self.assertNotEqual(row["password_hash"],self.password.encode())
    def test_disabling_roster_blocks_session(self):
        cid=self.request();alias=self.service.activate(cid,self.mail.code(),self.password)
        user=self.access._identify(self.access.login(alias,self.password))
        with self.store.connect() as db:db.execute("UPDATE employees SET enabled=0 WHERE employee_id='EMP-001'")
        with self.assertRaises(PermissionError):self.service.validate_employee_session(user)

if __name__=="__main__":unittest.main()
