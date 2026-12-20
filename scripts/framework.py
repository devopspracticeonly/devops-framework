"""Local Kind deployment framework. All external commands use argument arrays."""
import argparse, contextlib, json, os, re, shutil, subprocess, sys, time, uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RUNTIME = ROOT / "runtime"
CHART = ROOT / "helm/application-chart"
LABEL = "devops.framework/managed"
MODE = "devops.framework/mode"
OWNER = "devops.framework/id"
PROJECT = "devops-framework"
ALB = "devops-framework-alb"
NAME = re.compile(r"[a-z][a-z0-9-]{0,39}\Z")
HOST = re.compile(r"[a-z][a-z0-9-]{0,62}\.localhost\Z")
PATH = re.compile(r"/[A-Za-z0-9_./~-]*\Z")
PORT = re.compile(r"[0-9]+\Z")
class Error(Exception): pass

def ensure(condition, msg):
    if not condition: raise Error(msg)

def run(*args, capture=False, check=True, data=None, env=None):
    cmd = [str(x) for x in args]
    p = subprocess.run(cmd, cwd=ROOT, input=data, text=True,
                       stdout=subprocess.PIPE if capture else None,
                       stderr=subprocess.PIPE if capture else None, env=env)
    if check and p.returncode:
        raise Error("Command failed: " + " ".join(cmd) + ("\n" + p.stderr.strip() if capture else ""))
    return p.stdout.strip() if capture and not p.returncode else (None if capture else p.returncode)

def obj(*args):
    return json.loads(run(*args, capture=True))

def app_name(name):
    ensure(bool(NAME.fullmatch(name)) and not name.endswith("-"), "Invalid app name (1-40 lowercase DNS characters)")
    return name

def ns(app): return "df-" + app_name(app)
def values(app): return ROOT / "applications" / app_name(app) / "values.json"

def config(app, file=None):
    v = json.loads(Path(file or values(app)).read_text(encoding="utf-8"))
    ensure(type(v["replicaCount"]) is int and 1 <= v["replicaCount"] <= 20, "replicas must be 1..20")
    for p in (v["containerPort"], v["service"]["port"]):
        ensure(type(p) is int and 1 <= p <= 65535, "Invalid port")
    p = v["service"].get("nodePort")
    ensure(p is None or type(p) is int and 30000 <= p <= 32767, "NodePort must be null or 30000..32767")
    ensure(bool(HOST.fullmatch(v["route"]["host"])), "Use a simple *.localhost hostname")
    ensure(bool(PATH.fullmatch(v["health"]["path"])), "Unsafe or invalid health path")
    ensure(bool(re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._:/-]*", v["image"]["repository"])), "Invalid image repository")
    ensure(bool(re.fullmatch(r"[A-Za-z0-9_][A-Za-z0-9_.-]{0,127}", v["image"]["tag"])), "Invalid image tag")
    ensure(v["image"].get("pullPolicy", "IfNotPresent") in ("IfNotPresent", "Always", "Never"), "Invalid imagePullPolicy")
    return v

def render(routes, nodes):
    ensure(bool(nodes), "No Kind nodes found")
    for n in nodes: ensure(bool(re.fullmatch(r"[a-z0-9][a-z0-9-]*", n)), "Unsafe node name")
    lines = []
    seen = set()
    for app, host, port, health in sorted(routes):
        app_name(app)
        ensure(HOST.fullmatch(host) and PATH.fullmatch(health) and 30000 <= port <= 32767, "Invalid route")
        ensure(host not in seen, f"Duplicate hostname: {host}")
        seen.add(host)
        lines += [f"    acl route_{app} hdr(host),lower,field(1,:) -m str {host}",
                  f"    use_backend app_{app} if route_{app}"]
    route_rules = "\n".join(lines)
    lines = []
    for app, host, port, health in sorted(routes):
        lines += [f"backend app_{app}", "    balance roundrobin", f"    option httpchk GET {health}",
                  "    http-check expect status 200"]
        for n in nodes:
            lines.append(f"    server {n} {n}:{port} check inter 2s fall 3 rise 2 resolvers docker_dns resolve-prefer ipv4 init-addr last,libc,none")
    template = (ROOT / "haproxy/haproxy.cfg.template").read_text(encoding="ascii")
    ensure(template.count("# @ROUTES@")==1 and template.count("# @BACKENDS@")==1, "Invalid HAProxy template placeholders")
    return template.replace("# @ROUTES@", route_rules).replace("# @BACKENDS@", "\n".join(lines))

class Framework:
    def __init__(self, args):
        self.a = args
        self.context = args.context
        ensure(self.context.startswith("kind-"), "Only explicit kind-* contexts supported")
        self.cluster = self.context[5:]
        ensure(self.cluster and self.cluster in run("kind", "get", "clusters", capture=True).splitlines(), "Existing Kind cluster not found")
        self.nodes = run("kind", "get", "nodes", "--name", self.cluster, capture=True).splitlines()
        ensure(self.nodes, "No Kind nodes")
        kn = self.k("get", "nodes", "-o", "json", capture=True)
        ensure(set(self.nodes) == {x["metadata"]["name"] for x in json.loads(kn)["items"]}, "Context nodes do not match Kind nodes")
        self.network = args.network
        for n in self.nodes:
            info = obj("docker", "inspect", n)[0]
            ensure(info["Config"]["Labels"].get("io.x-k8s.kind.cluster") == self.cluster, "Docker node label mismatch")
            ensure(self.network in info["NetworkSettings"]["Networks"], f"{n} is not attached to {self.network}")
        RUNTIME.mkdir(exist_ok=True)
        identity = RUNTIME / "id"
        if not identity.exists(): identity.write_text(uuid.uuid4().hex, encoding="ascii")
        self.id = identity.read_text().strip()
        ensure(re.fullmatch(r"[0-9a-f]{32}", self.id), "Invalid framework ID")
        self.env = dict(os.environ, FRAMEWORK_ID=self.id, KIND_NETWORK=self.network)
        binding = RUNTIME / "cluster.json"
        expected = {"context": self.context, "network": self.network}
        if binding.exists():
            ensure(json.loads(binding.read_text()) == expected, "Workspace already bound to another cluster/network")
        else: binding.write_text(json.dumps(expected), encoding="utf-8")
        print("Cluster:", self.cluster, "| Context:", self.context, "| Nodes:", ", ".join(self.nodes), flush=True)

    def k(self, *args, **kw): return run("kubectl", "--context", self.context, *args, **kw)
    def h(self, *args, **kw): return run("helm", "--kube-context", self.context, *args, **kw)
    def list_releases(self, namespace):
        version = self.h("version","--short",capture=True)
        flags = ["--all"] if re.match(r"v3\.",version) else []
        ensure(re.match(r"v[34]\.",version),"Unsupported Helm version: "+version)
        return json.loads(self.h("list","-n",namespace,*flags,"-o","json",capture=True) or "[]")
    def namespaces(self):
        return {x["metadata"]["name"]: x["metadata"].get("labels", {}) for x in json.loads(self.k("get", "ns", "-o", "json", capture=True))["items"]}
    def owned(self, app, mode=None, create=False):
        name = ns(app)
        labels = self.namespaces().get(name)
        if labels is None and create:
            manifest = {"apiVersion":"v1","kind":"Namespace","metadata":{"name":name,"labels":{LABEL:"true", OWNER:self.id, MODE:mode}}}
            self.k("create", "-f", "-", data=json.dumps(manifest))
            labels = self.namespaces().get(name)
        ensure(labels is not None and labels.get(LABEL) == "true" and labels.get(OWNER) == self.id, f"Namespace {name} is not owned by this workspace")
        ensure(mode is None or labels.get(MODE) == mode, "Helm and GitOps must not manage the same app")
        return labels.get(MODE)
    def routes(self):
        names = self.namespaces()
        services = json.loads(self.k("get", "svc", "-A", "-l", LABEL+"=true", "-o", "json", capture=True))["items"]
        routes = []
        for s in services:
            m = s["metadata"]; app = m["name"]
            if not NAME.fullmatch(app) or m["namespace"] != ns(app) or names.get(m["namespace"], {}).get(OWNER) != self.id: continue
            spec = s["spec"]; ann = m.get("annotations", {})
            ensure(spec["type"] == "NodePort" and spec.get("externalTrafficPolicy") == "Cluster", "Expected NodePort/Cluster for "+app)
            ps = [p for p in spec["ports"] if p["name"] == "http"]
            ensure(len(ps) == 1 and "nodePort" in ps[0], "Missing HTTP NodePort for "+app)
            routes.append((app, ann["devops.framework/host"], ps[0]["nodePort"], ann["devops.framework/health-path"]))
        return routes
    def check_config(self, app, v):
        for other, host, _, _ in self.routes():
            ensure(other == app or host != v["route"]["host"], f"Hostname already used by {other}")
        p = v["service"].get("nodePort")
        if p is not None:
            for s in json.loads(self.k("get", "svc", "-A", "-o", "json", capture=True))["items"]:
                m = s["metadata"]
                if m["namespace"] == ns(app) and m["name"] == app: continue
                ensure(all(x.get("nodePort") != p for x in s["spec"].get("ports", [])), f"NodePort {p} already used by {m['namespace']}/{m['name']}")
        if v.get("monitoring", {}).get("enabled"):
            self.k("get", "crd", "servicemonitors.monitoring.coreos.com")
    def guard_alb(self):
        output = run("docker", "ps", "-aq", "--filter", "name=^/"+ALB+"$", capture=True)
        if output:
            labels = obj("docker", "inspect", ALB)[0]["Config"]["Labels"]
            ensure(labels.get("devops.framework.id") == self.id and labels.get("com.docker.compose.project") == PROJECT, "Existing ALB belongs to another workspace; will not modify")
        existing = run("docker", "ps", "-aq", "--filter", "label=com.docker.compose.project="+PROJECT, "--filter", "label=com.docker.compose.service=alb", capture=True)
        for cid in existing.splitlines():
            ensure(obj("docker", "inspect", cid)[0]["Config"]["Labels"].get("devops.framework.id") == self.id, "Compose project belongs to another workspace")
    def compose(self, *args): return run("docker", "compose", "-p", PROJECT, "-f", ROOT/"docker-compose.yml", *args, env=self.env)
    def refresh(self):
        self.guard_alb()
        routes = self.routes()
        candidate = RUNTIME/"candidate.cfg"; live = RUNTIME/"haproxy.cfg"
        candidate.write_text(render(routes, self.nodes), encoding="ascii")
        self.compose("run", "--rm", "--no-deps", "alb", "haproxy", "-c", "-f", "/usr/local/etc/haproxy/candidate.cfg")
        old = live.read_bytes() if live.exists() else None
        os.replace(candidate, live)
        try:
            self.compose("up", "-d", "--force-recreate", "alb")
        except Error:
            if old is not None:
                live.write_bytes(old)
                self.compose("up", "-d", "--force-recreate", "alb")
            raise
        print("Routes:", routes, flush=True)
    def verify(self, app):
        self.owned(app)
        self.k("-n", ns(app), "rollout", "status", "deployment/"+app, "--timeout=180s")
        self.k("-n", ns(app), "get", "pods,svc,endpointslices", "-o", "wide")
        route = next((r for r in self.routes() if r[0] == app), None)
        ensure(route is not None, "No route")
        _, host, _, health = route
        for _ in range(30):
            code = run("curl", "-sS", "--max-time", "5", "-o", os.devnull, "-w", "%{http_code}", "-H", "Host: "+host, "http://127.0.0.1:8086"+health, capture=True, check=False)
            if code == "200":
                print(f"Healthy: http://{host}:8086{health}")
                return
            time.sleep(2)
        run("docker", "logs", "--tail", "30", ALB, check=False)
        raise Error("Health check failed; inspect service endpoints and HAProxy target statistics")
    def deploy(self, app, vfile):
        ensure(app not in ("taskboard","secureboard"), "Use the dedicated full-stack deploy wrapper")
        v = config(app, vfile)
        self.check_config(app, v)
        self.owned(app, "helm", create=True)
        # Refuse pre-existing foreign objects even within our dedicated namespace.
        self.assert_objects(app)
        self.h("lint", CHART, "-f", vfile)
        self.h("upgrade", "--install", app, CHART, "-n", ns(app), "-f", vfile,
               "--atomic", "--wait", "--timeout", "5m", "--history-max", "10")
        self.refresh()
        self.verify(app)
    def assert_objects(self, app):
        for resource in ("deployment", "service", "configmap", "ingress", "hpa"):
            result = self.k("-n", ns(app), "get", resource, app, "--ignore-not-found", "-o", "json", capture=True)
            if result:
                ensure(json.loads(result)["metadata"].get("labels", {}).get(LABEL) == "true", "Refusing foreign resource "+resource+"/"+app)
        if self.k("get","crd","servicemonitors.monitoring.coreos.com",capture=True,check=False) is not None:
            result=self.k("-n",ns(app),"get","servicemonitor",app,"--ignore-not-found","-o","json",capture=True)
            if result:
                ensure(json.loads(result)["metadata"].get("labels",{}).get(LABEL)=="true","Refusing foreign ServiceMonitor")
    def rollback(self, app, revision):
        self.owned(app, "helm")
        old=json.loads(self.h("get","values",app,"-n",ns(app),"--revision",revision,"--all","-o","json",capture=True))
        self.check_config(app,old)
        self.h("rollback", app, revision, "-n", ns(app), "--wait", "--timeout", "5m")
        self.refresh()
        self.verify(app)
    def gitops(self, app, repo, revision):
        ensure(app not in ("taskboard","secureboard"), "Full-stack apps use dedicated Helm charts and local image pipelines")
        ensure(re.fullmatch(r"https://github\.com/[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+(?:\.git)?", repo), "Use a GitHub HTTPS repository URL without credentials")
        v = config(app)
        self.check_config(app, v)
        self.owned(app, "gitops", create=True)
        self.assert_objects(app)
        existing = self.k("-n", "argocd", "get", "application", "df-"+app, "--ignore-not-found", "-o", "json", capture=True)
        if existing: ensure(json.loads(existing)["metadata"].get("labels", {}).get(OWNER)==self.id, "Existing Argo app is not owned")
        spec = {"apiVersion":"argoproj.io/v1alpha1","kind":"Application","metadata":{"name":"df-"+app,"namespace":"argocd","labels":{LABEL:"true",OWNER:self.id}},
            "spec":{"project":"default","source":{"repoURL":repo,"targetRevision":revision,"path":"helm/application-chart",
                "helm":{"releaseName":app,"valueFiles":["../../applications/"+app+"/values.json"]}},
                "destination":{"server":"https://kubernetes.default.svc","namespace":ns(app)},
                "syncPolicy":{"automated":{"prune":False,"selfHeal":True}}}}
        self.k("apply", "-f", "-", data=json.dumps(spec))
        print("Argo Application registered. Wait for Synced/Healthy, then refresh and verify.")
    def wait_gitops(self, app, commit):
        self.owned(app,"gitops")
        for _ in range(90):
            a=json.loads(self.k("-n","argocd","get","application","df-"+app,"-o","json",capture=True))
            ensure(a["metadata"].get("labels",{}).get(OWNER)==self.id,"Foreign Argo app")
            status=a.get("status",{}); sync=status.get("sync",{})
            if sync.get("status")=="Synced" and sync.get("revision")==commit and status.get("health",{}).get("status")=="Healthy":
                self.refresh(); self.verify(app); return
            time.sleep(5)
        raise Error("Argo CD did not sync the expected commit; inspect Application status")
    def cleanup(self, app):
        mode = self.owned(app)
        ensure(mode in ("helm","gitops"), "Unknown ownership mode")
        self.assert_objects(app)
        if mode == "helm":
            releases = self.list_releases(ns(app))
            if any(x["name"] == app for x in releases):
                self.h("uninstall", app, "-n", ns(app), "--wait", "--timeout", "3m")
        else:
            a = self.k("-n","argocd","get","application","df-"+app,"--ignore-not-found","-o","json",capture=True)
            if a:
                meta=json.loads(a)["metadata"]
                ensure(meta.get("labels",{}).get(OWNER)==self.id and not meta.get("finalizers"), "Foreign Argo app or cascading finalizer; manual review required")
                self.k("-n","argocd","delete","application","df-"+app,"--wait=true")
            self.k("-n",ns(app),"delete","deployment,service,configmap,ingress,hpa",app,"--ignore-not-found")
            if self.k("get","crd","servicemonitors.monitoring.coreos.com",capture=True,check=False) is not None:
                sm=self.k("-n",ns(app),"get","servicemonitor",app,"--ignore-not-found","-o","json",capture=True)
                if sm:
                    ensure(json.loads(sm)["metadata"].get("labels",{}).get(LABEL)=="true","Foreign ServiceMonitor")
                    self.k("-n",ns(app),"delete","servicemonitor",app,"--ignore-not-found")
        self.refresh()
        print("Namespace intentionally retained:", ns(app))

@contextlib.contextmanager
def lock():
    RUNTIME.mkdir(exist_ok=True)
    p = RUNTIME/"lock"
    try: p.mkdir()
    except FileExistsError: raise Error("Another operation active (or stale runtime/lock; inspect before removing)")
    try: yield
    finally: p.rmdir()

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--context", default=os.getenv("FRAMEWORK_CONTEXT","kind-dev-cluster"))
    parser.add_argument("--network", default=os.getenv("KIND_NETWORK","kind"))
    sub = parser.add_subparsers(dest="action",required=True)
    for a in ("precheck","refresh","stop-alb"): sub.add_parser(a)
    for a in ("deploy","verify","history","cleanup","rollback","gitops","wait-gitops"):
        p=sub.add_parser(a); p.add_argument("--app",required=True,type=app_name)
        if a=="deploy": p.add_argument("--values")
        if a=="rollback": p.add_argument("--revision",required=True,type=int)
        if a=="gitops": p.add_argument("--repo",required=True); p.add_argument("--revision",default="main")
        if a=="wait-gitops": p.add_argument("--commit",required=True)
        if a=="cleanup": p.add_argument("--yes",action="store_true")
    a=parser.parse_args()
    for t in ("docker","kind","kubectl","helm","curl"): ensure(shutil.which(t), "Missing "+t)
    with lock():
        f=Framework(a)
        if a.action=="precheck":
            f.guard_alb(); f.compose("config","--quiet"); print("Precheck passed")
        elif a.action=="deploy": f.deploy(a.app, Path(a.values).resolve() if a.values else values(a.app))
        elif a.action=="verify": f.verify(a.app)
        elif a.action=="history": f.owned(a.app,"helm"); f.h("history",a.app,"-n",ns(a.app))
        elif a.action=="rollback": ensure(a.revision>0,"Revision must be positive"); f.rollback(a.app,a.revision)
        elif a.action=="refresh": f.refresh()
        elif a.action=="gitops": f.gitops(a.app,a.repo,a.revision)
        elif a.action=="wait-gitops": f.wait_gitops(a.app,a.commit)
        elif a.action=="cleanup": ensure(a.yes,"Pass --yes to remove only the named application"); f.cleanup(a.app)
        elif a.action=="stop-alb": f.guard_alb(); f.compose("stop","alb")
if __name__=="__main__":
    try: main()
    except (Error, KeyError, ValueError, TypeError, OSError) as e:
        print("ERROR:",e,file=sys.stderr); sys.exit(1)
