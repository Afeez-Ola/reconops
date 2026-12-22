"""Loopback HTTP smoke test through the same endpoints used by the browser."""
import json,re,tempfile,threading,unittest
from http.cookiejar import CookieJar
from http.server import HTTPServer
from pathlib import Path
from urllib.parse import urlencode
from urllib.request import build_opener,HTTPCookieProcessor
from portal import create_portal,handler

class PortalHTTPTests(unittest.TestCase):
    def test_onboard_and_approve_through_http(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)
            app=create_portal(p/"app.db",p/"outbox")
            server=HTTPServer(("127.0.0.1",0),handler(app))
            worker=threading.Thread(target=server.serve_forever,daemon=True);worker.start()
            try:
                root=f"http://127.0.0.1:{server.server_port}"
                opener=build_opener(HTTPCookieProcessor(CookieJar()))
                def get(path):return opener.open(root+path,timeout=5).read().decode()
                def post(path,fields,html):
                    token=re.search(r'name="csrf" value="([^"]+)"',html).group(1)
                    return opener.open(root+path,data=urlencode(dict(fields,csrf=token)).encode(),timeout=5).read().decode()
                html=get("/onboard")
                html=post("/onboard",dict(employee_id="EMP-002",first="Noah",last="Reed",contact="noah.reed@example.test"),html)
                out=json.loads(next((p/"outbox").glob("*.json")).read_text())
                code=re.search(r"\b\d{8}\b",out["body"]).group()
                html=post("/activate",dict(code=code,password="fictional-http-test-password"),html)
                self.assertIn("noah.reed@recon.example",html)
                html=get("/login")
                html=post("/login",dict(email="noah.reed@recon.example",password="fictional-http-test-password"),html)
                self.assertIn("Operations dashboard",html)
                self.assertIn("Supervisor",html)
                tid=next(r["ticket_id"] for r in app.store.snapshot() if r["status"]=="PENDING_APPROVAL")
                html=get("/ticket/"+tid);self.assertIn("Approve proposed correction",html)
                html=post("/ticket/"+tid,dict(action="APPROVE"),html)
                self.assertIn("Approved For Correction",html)
            finally:server.shutdown();server.server_close();worker.join()
if __name__=="__main__":unittest.main()
