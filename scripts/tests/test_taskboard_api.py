import importlib.util, json, threading, unittest, urllib.request, urllib.error
from pathlib import Path
from http.server import ThreadingHTTPServer
spec=importlib.util.spec_from_file_location("taskboard_api",Path(__file__).resolve().parents[1]/"applications/backend/app.py")
api=importlib.util.module_from_spec(spec);spec.loader.exec_module(api)
class MemoryStore:
    def __init__(self): self.rows={};self.next=1
    def health(self): return True
    def list(self): return list(self.rows.values())
    def create(self,title):
        i=self.next;self.next+=1;self.rows[i]={"id":i,"title":title,"done":False};return self.rows[i]
    def update(self,i,done):
        if i in self.rows: self.rows[i]["done"]=done;return self.rows[i]
    def delete(self,i): return self.rows.pop(i,None)
class APITest(unittest.TestCase):
    def setUp(self):
        api.Handler.store=MemoryStore()
        self.server=ThreadingHTTPServer(("127.0.0.1",0),api.Handler)
        self.thread=threading.Thread(target=self.server.serve_forever,daemon=True);self.thread.start()
    def tearDown(self):
        self.server.shutdown();self.server.server_close();self.thread.join()
    def request(self,path,method="GET",value=None):
        req=urllib.request.Request(f"http://127.0.0.1:{self.server.server_port}"+path,method=method,
            data=json.dumps(value).encode() if value is not None else None,headers={"Content-Type":"application/json"})
        try: res=urllib.request.urlopen(req,timeout=3)
        except urllib.error.HTTPError as e: res=e
        with res:
            data=res.read()
            return res.status,json.loads(data) if data else None
    def test_crud(self):
        self.assertEqual(self.request("/api/health")[0],200)
        status,task=self.request("/api/tasks","POST",{"title":"  Review rollout  "})
        self.assertEqual(status,201);self.assertEqual(task["title"],"Review rollout")
        path="/api/tasks/"+str(task["id"])
        self.assertEqual(self.request("/api/tasks")[1],[task])
        self.assertTrue(self.request(path,"PATCH",{"done":True})[1]["done"])
        self.assertEqual(self.request(path,"DELETE")[0],204)
        self.assertEqual(self.request("/api/tasks")[1],[])
    def test_validation(self):
        for title in [""," "*5,17,"x"*161]:
            self.assertEqual(self.request("/api/tasks","POST",{"title":title})[0],400)
        self.assertEqual(self.request("/api/tasks/1","PATCH",{"done":"true"})[0],400)
    def test_not_found(self):
        self.assertEqual(self.request("/api/tasks/999","DELETE")[0],404)
        self.assertEqual(self.request("/missing")[0],404)
    def test_liveness_independent(self):
        def fail(): raise RuntimeError("simulated DB unavailable")
        api.Handler.store.health=fail
        self.assertEqual(self.request("/live")[0],200)
        self.assertEqual(self.request("/api/health")[0],503)
if __name__=="__main__":unittest.main()
