import sys, unittest, json
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
import framework as f

class FrameworkTests(unittest.TestCase):
    def test_multi_routes(self):
        s=f.render([("frontend","frontend.localhost",30085,"/"),("demo","demo.localhost",30086,"/health")],["dev-cluster-worker","dev-cluster-worker2"])
        self.assertIn("use_backend app_frontend if route_frontend",s)
        self.assertIn("dev-cluster-worker:30086",s)
        self.assertEqual(s.count("resolve-prefer ipv4"),4)
        self.assertIn("hdr(host),lower,field(1,:)",s)
    def test_unknown_host(self):
        self.assertIn("return status 404",f.render([],["worker"]))
    def test_duplicate_host(self):
        with self.assertRaises(f.Error): f.render([("one","same.localhost",30085,"/"),("two","same.localhost",30086,"/")],["worker"])
    def test_injection(self):
        for r in [("app","bad.localhost\n",30085,"/"),("app","ok.localhost",30085,"/\n"),("app","ok.localhost",80,"/")]:
            with self.assertRaises(f.Error): f.render([r],["worker"])
        with self.assertRaises(f.Error): f.render([],["bad node"])
    def test_samples(self):
        for app in ("frontend","checkout","demo"): self.assertTrue(f.config(app)["route"]["host"].endswith(".localhost"))
    def test_namespace_guard(self):
        o=f.Framework.__new__(f.Framework); o.id="abc"
        o.namespaces=lambda: {"df-demo":{f.LABEL:"true",f.OWNER:"foreign",f.MODE:"helm"}}
        with self.assertRaises(f.Error): o.owned("demo","helm")
        o.namespaces=lambda: {"df-demo":{f.LABEL:"true",f.OWNER:"abc",f.MODE:"gitops"}}
        with self.assertRaises(f.Error): o.owned("demo","helm")
    def test_port_collision(self):
        o=f.Framework.__new__(f.Framework); o.routes=lambda:[]
        o.k=lambda *a,**kw:json.dumps({"items":[{"metadata":{"namespace":"other","name":"svc"},"spec":{"ports":[{"nodePort":30085}]}}]})
        v=f.config("demo"); v["service"]["nodePort"]=30085
        with self.assertRaises(f.Error): o.check_config("demo",v)
    def test_routes_only_owned(self):
        o=f.Framework.__new__(f.Framework); o.id="abc"
        o.namespaces=lambda:{"df-demo":{f.OWNER:"abc"},"df-other":{f.OWNER:"foreign"}}
        def service(app):
            return {"metadata":{"name":app,"namespace":"df-"+app,"annotations":{"devops.framework/host":app+".localhost","devops.framework/health-path":"/"}},"spec":{"type":"NodePort","externalTrafficPolicy":"Cluster","ports":[{"name":"http","nodePort":30085}]}}
        o.k=lambda *a,**kw:json.dumps({"items":[service("demo"),service("other")]})
        self.assertEqual(o.routes(),[("demo","demo.localhost",30085,"/")])
if __name__=="__main__": unittest.main()
