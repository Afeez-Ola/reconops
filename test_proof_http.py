import json,re,tempfile,threading,unittest
from http.cookiejar import CookieJar
from http.server import HTTPServer
from pathlib import Path
from urllib.parse import urlencode
from urllib.request import build_opener,HTTPCookieProcessor,Request
from portal import create_portal,handler
from test_proofs import PNG

class ProofHTTPTests(unittest.TestCase):
    def test_authenticated_multipart_proof_and_retrieval(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d);app=create_portal(p/"app.db",p/"outbox")
            server=HTTPServer(("127.0.0.1",0),handler(app))
            worker=threading.Thread(target=server.serve_forever,daemon=True);worker.start()
            try:
                root=f"http://127.0.0.1:{server.server_port}"
                opener=build_opener(HTTPCookieProcessor(CookieJar()))
                def get(path):return opener.open(root+path,timeout=5).read().decode()
                def csrf(html):return re.search(r'name="csrf" value="([^"]+)"',html).group(1)
                def post(path,fields,html):return opener.open(root+path,data=urlencode(dict(fields,csrf=csrf(html))).encode(),timeout=5).read().decode()
                html=post("/onboard",dict(employee_id="EMP-001",first="Ava",last="Morgan",contact="ava.morgan@example.test"),get("/onboard"))
                out=json.loads(next((p/"outbox").glob("*.json")).read_text());code=re.search(r"\b\d{8}\b",out["body"]).group()
                html=post("/activate",dict(code=code,password="demo-proof-only-password"),html)
                html=post("/login",dict(email="ava.morgan@recon.example",password="demo-proof-only-password"),get("/login"))
                tid=next(r["ticket_id"] for r in app.store.snapshot() if r["status"]=="PENDING_APPROVAL");html=get("/ticket/"+tid)
                boundary="proof-test-boundary-123";parts=[]
                def field(n,v):return f'--{boundary}\r\nContent-Disposition: form-data; name="{n}"\r\n\r\n{v}\r\n'.encode()
                parts+=[field("csrf",csrf(html)),field("action","ATTACH_PROOF"),f'--{boundary}\r\nContent-Disposition: form-data; name="proof"; filename="demo.png"\r\nContent-Type: image/png\r\n\r\n'.encode()+PNG+b"\r\n",f"--{boundary}--\r\n".encode()]
                html=opener.open(Request(root+"/ticket/"+tid,data=b"".join(parts),headers={"Content-Type":"multipart/form-data; boundary="+boundary}),timeout=5).read().decode()
                self.assertIn("demo.png",html);self.assertIn("Proof Attached",html)
                proof=app.store.list_proofs(tid)[0]
                response=opener.open(root+"/proof/"+proof["proof_id"],timeout=5)
                self.assertEqual(response.headers.get_content_type(),"image/png")
                self.assertEqual(response.read(),PNG)
            finally:server.shutdown();server.server_close();worker.join()
if __name__=="__main__":unittest.main()
