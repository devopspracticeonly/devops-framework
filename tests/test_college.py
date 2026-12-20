import importlib.util,sys,json,secrets,threading,unittest,urllib.request,urllib.error
from pathlib import Path
from http.server import ThreadingHTTPServer
src=Path(__file__).resolve().parents[1]/"applications/backend/college"
sys.path.insert(0,str(src))
spec=importlib.util.spec_from_file_location("college_api",src/"app.py")
api=importlib.util.module_from_spec(spec);spec.loader.exec_module(api)
from demo_data import STUDENTS,results
class Fake:
    def __init__(self):self.sessions={}
    def login(self,u,p):
        if u not in ("CS24001","CS24002") or p!="demo-test-only-123":return None
        user={"id":1 if u=="CS24001" else 2,"username":u};token=secrets.token_urlsafe(32);self.sessions[token]=user;return user,token
    def session(self,t):return self.sessions.get(t)
    def logout(self,t):self.sessions.pop(t,None)
    def profile(self,u):return STUDENTS[u-1]
    def marks(self,u):return [{"semester":s,"code":c,"subject":n,"internal":a,"external":b,"attended":at,"classes":cl} for s,c,n,a,b,at,cl in results(u-1)]
class CollegeTests(unittest.TestCase):
    def setUp(self):
        api.Handler.store=Fake();self.server=ThreadingHTTPServer(("127.0.0.1",0),api.Handler);self.thread=threading.Thread(target=self.server.serve_forever,daemon=True);self.thread.start()
    def tearDown(self):self.server.shutdown();self.server.server_close();self.thread.join()
    def request(self,path,method="GET",body=None,cookie=None,csrf=True):
        headers={"Content-Type":"application/json"}
        if csrf:headers["X-College-Request"]="1"
        if cookie:headers["Cookie"]=cookie
        req=urllib.request.Request(f"http://127.0.0.1:{self.server.server_port}"+path,method=method,data=json.dumps(body).encode() if body is not None else None,headers=headers)
        try:r=urllib.request.urlopen(req,timeout=5)
        except urllib.error.HTTPError as e:r=e
        with r:
            raw=r.read();return r.status,json.loads(raw) if raw else None,r.headers.get("Set-Cookie","")
    def login(self,roll):
        status,user,cookie=self.request("/api/login","POST",{"roll":roll,"password":"demo-test-only-123"})
        self.assertEqual(status,200);self.assertEqual(user["roll"],roll.upper());self.assertIn("HttpOnly",cookie);return cookie.split(";",1)[0]
    def test_records_isolated(self):
        self.assertEqual(self.request("/api/results")[0],401)
        a=self.login("cs24001");b=self.login("CS24002")
        self.assertEqual(self.request("/api/me",cookie=a)[1]["roll"],"CS24001")
        self.assertEqual(self.request("/api/me?roll=CS24001",cookie=b)[1]["roll"],"CS24002")
        ar=self.request("/api/results?roll=CS24002",cookie=a)[1];br=self.request("/api/results",cookie=b)[1]
        self.assertEqual(len(ar),15);self.assertNotEqual(ar,br)
        self.assertEqual(self.request("/api/logout","POST",cookie=a)[0],204)
        self.assertEqual(self.request("/api/results",cookie=a)[0],401)
    def test_invalid_credentials_and_no_registration(self):
        self.assertEqual(self.request("/api/login","POST",{"roll":"CS24001","password":"wrong"})[0],401)
        self.assertEqual(self.request("/api/login","POST",{"roll":"CS24001","password":"demo-test-only-123"},csrf=False)[0],403)
        self.assertNotEqual(self.request("/api/register","POST",{"roll":"CS24004","password":"demo-test-only-123"})[0],201)
    def test_data_and_password_hash(self):
        for variant in range(3):
            rows=list(results(variant));self.assertEqual(len(rows),15)
            for _,_,_,i,e,a,c in rows:self.assertTrue(0<=i<=30 and 0<=e<=70 and 0<=a<=c)
        salt,digest=api.hash_password("not-real-password");self.assertTrue(api.matches("not-real-password",salt,digest));self.assertFalse(api.matches("wrong",salt,digest))
if __name__=="__main__":unittest.main()
