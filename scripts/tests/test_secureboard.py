import importlib.util,json,secrets,threading,unittest,urllib.request,urllib.error
from pathlib import Path
from http.server import ThreadingHTTPServer
spec=importlib.util.spec_from_file_location("secureboard_api",Path(__file__).resolve().parents[1]/"applications/backend/secureboard/app.py")
api=importlib.util.module_from_spec(spec);spec.loader.exec_module(api)

class Fake:
    def __init__(self):self.users={};self.sessions={};self.rows={};self.ids=0
    def health(self):return True
    def register(self,u,p):
        if u in self.users:return None
        self.ids+=1;s,d=api.hash_password(p);self.users[u]={"id":self.ids,"username":u,"salt":s,"digest":d};return {"id":self.ids,"username":u}
    def login(self,u,p):
        user=self.users.get(u)
        if not user or not api.matches(p,user["salt"],user["digest"]):return None
        token=secrets.token_urlsafe(32);self.sessions[token]={"id":user["id"],"username":u};return self.sessions[token],token
    def session(self,t):return self.sessions.get(t)
    def logout(self,t):self.sessions.pop(t,None)
    def tasks(self,u):return [v for v in self.rows.values() if v["owner"]==u]
    def create(self,u,title,priority):
        self.ids+=1;v={"id":self.ids,"owner":u,"title":title,"priority":priority,"done":False};self.rows[self.ids]=v;return v
    def update(self,u,i,done):
        if i in self.rows and self.rows[i]["owner"]==u:self.rows[i]["done"]=done;return self.rows[i]
    def delete(self,u,i):
        if i in self.rows and self.rows[i]["owner"]==u:return self.rows.pop(i)
    def delete_account(self,u,p):return False

class Tests(unittest.TestCase):
    def setUp(self):
        api.Handler.store=Fake()
        self.server=ThreadingHTTPServer(("127.0.0.1",0),api.Handler)
        self.thread=threading.Thread(target=self.server.serve_forever,daemon=True);self.thread.start()
    def tearDown(self):
        self.server.shutdown();self.server.server_close();self.thread.join()
    def request(self,path,method="GET",body=None,cookie=None,csrf=True):
        h={"Content-Type":"application/json"}
        if csrf:h["X-Secureboard-Request"]="1"
        if cookie:h["Cookie"]=cookie
        req=urllib.request.Request(f"http://127.0.0.1:{self.server.server_port}"+path,method=method,data=json.dumps(body).encode() if body is not None else None,headers=h)
        try:r=urllib.request.urlopen(req,timeout=5)
        except urllib.error.HTTPError as e:r=e
        with r:
            raw=r.read()
            return r.status,json.loads(raw) if raw else None,r.headers.get("Set-Cookie","")
    def signup(self,u):
        c={"username":u,"password":"testing-only-password-123"}
        self.assertEqual(self.request("/api/register","POST",c)[0],201)
        status,user,cookie=self.request("/api/login","POST",c)
        self.assertEqual(status,200);self.assertEqual(user["username"],u)
        self.assertIn("HttpOnly",cookie);self.assertIn("SameSite=Strict",cookie)
        return cookie.split(";",1)[0]
    def test_auth_and_private_tasks(self):
        self.assertEqual(self.request("/api/tasks")[0],401)
        a=self.signup("alice");b=self.signup("bobby")
        status,t,_=self.request("/api/tasks","POST",{"title":"Private","priority":"high"},a)
        self.assertEqual(status,201);path="/api/tasks/"+str(t["id"])
        self.assertEqual(self.request("/api/tasks",cookie=b)[1],[])
        self.assertEqual(self.request(path,"PATCH",{"done":True},b)[0],404)
        self.assertEqual(self.request(path,"DELETE",cookie=b)[0],404)
        self.assertEqual(self.request(path,"PATCH",{"done":True},a)[1]["done"],True)
        self.assertEqual(self.request("/api/logout","POST",cookie=a)[0],204)
        self.assertEqual(self.request("/api/tasks",cookie=a)[0],401)
    def test_reject_invalid(self):
        self.assertEqual(self.request("/api/register","POST",{"username":"a","password":"short"})[0],400)
        self.assertEqual(self.request("/api/register","POST",{"username":"valid","password":"long-password-123"},csrf=False)[0],403)
        self.assertEqual(self.request("/api/login","POST",{"username":"unknown","password":"wrong"})[0],401)
    def test_password_hash_and_salt(self):
        a,x=api.hash_password("same-password");b,y=api.hash_password("same-password")
        self.assertNotEqual(a,b);self.assertNotEqual(x,y);self.assertTrue(api.matches("same-password",a,x));self.assertFalse(api.matches("bad-password",a,x))
    def test_duplicate_account(self):
        c={"username":"user123","password":"example-password-123"}
        self.assertEqual(self.request("/api/register","POST",c)[0],201)
        self.assertEqual(self.request("/api/register","POST",c)[0],409)
if __name__=="__main__":unittest.main()

class HelmCompatibility(unittest.TestCase):
    def test_release_list_versions(self):
        import sys
        sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
        import framework
        for version,expected in [("v3.19.0",True),("v4.0.0",False)]:
            obj=framework.Framework.__new__(framework.Framework)
            calls=[]
            def h(*args,**kw):
                calls.append(args)
                return version if args[0]=="version" else "[]"
            obj.h=h
            self.assertEqual(obj.list_releases("df-secureboard"),[])
            self.assertEqual("--all" in calls[-1],expected)
