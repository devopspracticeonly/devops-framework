import sys, unittest, json
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
import framework as f
import college as c

class FrameworkTests(unittest.TestCase):
    def test_multi_routes(self):
        s=f.render([("college","college.localhost",30085,"/health"),
                    ("existing","existing.localhost",30086,"/health")],["dev-cluster-worker","dev-cluster-worker2"])
        self.assertIn("use_backend app_college if route_college",s)
        self.assertIn("use_backend app_existing if route_existing",s)
        self.assertIn("dev-cluster-worker:30086",s)
        self.assertEqual(s.count("resolve-prefer ipv4"),4)
    def test_unknown_host(self):
        self.assertIn("return status 404",f.render([],["worker"]))
    def test_duplicate_host(self):
        with self.assertRaises(f.Error):
            f.render([("one","same.localhost",30085,"/"),("two","same.localhost",30086,"/")],["worker"])
    def test_injection(self):
        for route in [("app","bad.localhost\n",30085,"/"),("app","ok.localhost",30085,"/\n"),("app","ok.localhost",80,"/")]:
            with self.assertRaises(f.Error): f.render([route],["worker"])
        with self.assertRaises(f.Error): f.render([],["bad node"])
    def test_namespace_guard(self):
        o=f.Framework.__new__(f.Framework); o.id="abc"
        o.namespaces=lambda: {"df-college":{f.LABEL:"true",f.OWNER:"foreign",f.MODE:"helm"}}
        with self.assertRaises(f.Error): o.owned("college","helm")
        o.namespaces=lambda: {"df-college":{f.LABEL:"true",f.OWNER:"abc",f.MODE:"gitops"}}
        with self.assertRaises(f.Error): o.owned("college","helm")
        with self.assertRaises(f.Error): o.owned("existing","helm",create=True)
    def test_port_collision(self):
        o=f.Framework.__new__(f.Framework); o.routes=lambda:[]
        o.k=lambda *a,**kw:json.dumps({"items":[{"metadata":{"namespace":"other","name":"svc"},"spec":{"ports":[{"nodePort":30085}]}}]})
        with self.assertRaises(f.Error): o.check_config("college",{"route":{"host":"college.localhost"},"service":{"nodePort":30085}})
    def test_routes_only_owned_preserves_other_owned_apps(self):
        o=f.Framework.__new__(f.Framework); o.id="abc"
        o.namespaces=lambda:{"df-college":{f.OWNER:"abc"},"df-existing":{f.OWNER:"abc"},"df-foreign":{f.OWNER:"other"}}
        def service(app,port):
            return {"metadata":{"name":app,"namespace":"df-"+app,"annotations":{"devops.framework/host":app+".localhost","devops.framework/health-path":"/health"}},"spec":{"type":"NodePort","externalTrafficPolicy":"Cluster","ports":[{"name":"http","nodePort":port}]}}
        o.k=lambda *a,**kw:json.dumps({"items":[service("college",30085),service("existing",30086),service("foreign",30087)]})
        self.assertEqual(o.routes(),[("college","college.localhost",30085,"/health"),("existing","existing.localhost",30086,"/health")])
    def test_release_list_helm_3_and_4(self):
        for version,flags in [("v3.19.0",["--all"]),("v4.0.0",[])]:
            o=f.Framework.__new__(f.Framework)
            with patch.object(o,"h",side_effect=[version,"[]"]) as h:
                self.assertEqual(o.list_releases("df-college"),[])
                h.assert_called_with("list","-n","df-college",*flags,"-o","json",capture=True)
    def test_existing_pvc_missing_secret_stops(self):
        o=f.Framework.__new__(f.Framework); o.id="abc"
        with patch.object(o,"k",side_effect=["",json.dumps({"metadata":{"labels":{c.MARK:"true"}}})]) as k:
            with self.assertRaisesRegex(f.Error,"credentials missing"): c.ensure_secret(o)
            self.assertEqual(k.call_count,2)
    def test_existing_secret_retained(self):
        o=f.Framework.__new__(f.Framework); o.id="abc"
        secret={"metadata":{"labels":{c.MARK:"true",f.OWNER:"abc"}},"data":{"POSTGRES_USER":"x","POSTGRES_PASSWORD":"x","POSTGRES_DB":"x"}}
        with patch.object(o,"k",side_effect=[json.dumps(secret),json.dumps({"metadata":{"labels":{c.MARK:"true"}}})]) as k:
            c.ensure_secret(o)
            self.assertEqual(k.call_count,2)
    def test_live_identity_missing_guard(self):
        import tempfile
        from types import SimpleNamespace
        with tempfile.TemporaryDirectory() as tmp, patch.object(f,"RUNTIME",Path(tmp)), patch.object(f,"run",side_effect=["dev-cluster","node","existing-alb"]), patch.object(f,"obj",return_value=[{"Config":{"Labels":{"io.x-k8s.kind.cluster":"dev-cluster"}},"NetworkSettings":{"Networks":{"kind":{}}}}]), patch.object(f.Framework,"k",return_value=json.dumps({"items":[{"metadata":{"name":"node"}}]})), patch.object(f.Framework,"namespaces",return_value={}):
            with self.assertRaisesRegex(f.Error,"runtime/id is missing"):
                f.Framework(SimpleNamespace(context="kind-dev-cluster",network="kind"))
            self.assertFalse((Path(tmp)/"id").exists())
if __name__=="__main__": unittest.main()
