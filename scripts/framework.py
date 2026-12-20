"""Local Kind deployment framework. All external commands use argument arrays."""
import argparse, contextlib, json, os, re, shutil, subprocess, sys, time, uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RUNTIME = ROOT / "runtime"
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
        if not identity.exists():
            existing = run("docker", "ps", "-aq", "--filter", "name=^/"+ALB+"$", capture=True)
            namespaces = self.namespaces()
            owned = any(labels.get(LABEL) == "true" for labels in namespaces.values())
            ensure(not existing and not owned and "df-college" not in namespaces,
                   "Existing framework resources found but runtime/id is missing; restore the original identity")
            identity.write_text(uuid.uuid4().hex, encoding="ascii")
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
        ensure(app == "college", "Only College may be managed by this repository")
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
    for action in ("precheck", "refresh"):
        sub.add_parser(action)
    p = sub.add_parser("history")
    p.add_argument("--app", choices=["college"], default="college")
    a=parser.parse_args()
    for t in ("docker","kind","kubectl","helm","curl"): ensure(shutil.which(t), "Missing "+t)
    with lock():
        f=Framework(a)
        if a.action=="precheck":
            f.guard_alb(); f.compose("config","--quiet"); print("Precheck passed")
        elif a.action=="history":
            f.owned("college","helm")
            f.h("history","college","-n","df-college")
        elif a.action=="refresh": f.refresh()
if __name__=="__main__":
    try: main()
    except (Error, KeyError, ValueError, TypeError, OSError) as e:
        print("ERROR:",e,file=sys.stderr); sys.exit(1)
