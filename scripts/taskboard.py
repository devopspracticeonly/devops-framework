"""Addon for the existing devops-framework; run from the existing checkout."""
import argparse, hashlib, json, os, secrets, shutil, sys, urllib.request, time
from pathlib import Path
HERE=Path(__file__).resolve().parent
ROOT=HERE.parent
sys.path.insert(0,str(ROOT/"scripts"))
try: import framework as fw
except ImportError: raise SystemExit("Place the taskboard folder inside the existing devops-framework root.")
APP="taskboard"
NS="df-taskboard"
SECRET="taskboard-db-credentials"
PVC="data-taskboard-db-0"
MARK="taskboard.local/managed"
CHART=ROOT/"helm/taskboard-chart"
ROUTE="taskboard.localhost"

def fingerprints():
    out={}
    for part,name in (("frontend","taskboard-ui"),("backend","taskboard-api")):
        h=hashlib.sha256()
        for path in sorted((ROOT/"applications"/part).iterdir()):
            if path.is_file():
                h.update(path.name.encode()); h.update(path.read_bytes())
        out[part]=name+":"+h.hexdigest()[:16]
    return out

def guard_release(f):
    releases=json.loads(f.h("list","-n",NS,"-o","json",capture=True) or "[]")
    for r in releases:
        if r["name"]==APP:
            fw.ensure(r["chart"].startswith("taskboard-"),"Foreign Helm release named taskboard")
    for kind,name in (("deployment",APP),("deployment","taskboard-api"),("service",APP),("service","taskboard-api"),("service","taskboard-db"),("statefulset","taskboard-db")):
        raw=f.k("-n",NS,"get",kind,name,"--ignore-not-found","-o","json",capture=True)
        if raw:
            m=json.loads(raw)["metadata"]
            fw.ensure(m.get("labels",{}).get(MARK)=="true" and m.get("annotations",{}).get("meta.helm.sh/release-name")==APP and m.get("annotations",{}).get("meta.helm.sh/release-namespace")==NS,"Refusing foreign object "+kind+"/"+name)
    return any(r["name"]==APP for r in releases)

def ensure_secret(f):
    raw=f.k("-n",NS,"get","secret",SECRET,"--ignore-not-found","-o","json",capture=True)
    claim=f.k("-n",NS,"get","pvc",PVC,"--ignore-not-found","-o","json",capture=True)
    if claim:
        fw.ensure(json.loads(claim)["metadata"].get("labels",{}).get(MARK)=="true","Foreign PVC; will not reuse")
        fw.ensure(raw,"Existing database PVC but credentials missing. Recover original secret; refusing password replacement.")
    if raw:
        m=json.loads(raw)["metadata"]
        fw.ensure(m.get("labels",{}).get(MARK)=="true" and m.get("labels",{}).get(fw.OWNER)==f.id,"Refusing foreign database secret")
        fw.ensure({"POSTGRES_USER","POSTGRES_PASSWORD","POSTGRES_DB"} <= json.loads(raw).get("data",{}).keys(),"Database secret has missing keys")
    else:
        spec={"apiVersion":"v1","kind":"Secret","metadata":{"name":SECRET,"namespace":NS,"labels":{MARK:"true",fw.OWNER:f.id}},"type":"Opaque","stringData":{"POSTGRES_USER":"taskboard","POSTGRES_DB":"taskboard","POSTGRES_PASSWORD":secrets.token_urlsafe(32)}}
        f.k("create","-f","-",data=json.dumps(spec))

def build(f):
    images=fingerprints()
    for part,tag in images.items():
        fw.run("docker","build","-t",tag,ROOT/"applications"/part)
        fw.run("kind","load","docker-image",tag,"--name",f.cluster)
    return images

def http(path,method="GET",body=None):
    req=urllib.request.Request("http://127.0.0.1:8086"+path,method=method,data=json.dumps(body).encode() if body is not None else None,headers={"Host":ROUTE,"Content-Type":"application/json"})
    with urllib.request.build_opener(urllib.request.ProxyHandler({})).open(req,timeout=15) as res:
        return res.status,json.loads(res.read()) if res.status!=204 else None

def smoke(f):
    f.verify(APP)
    f.k("-n",NS,"rollout","status","deployment/taskboard-api","--timeout=180s")
    f.k("-n",NS,"rollout","status","statefulset/taskboard-db","--timeout=180s")
    for _ in range(15):
        try:
            status,health=http("/api/health")
            if health.get("database")=="connected": break
        except (OSError,ValueError): pass
        time.sleep(2)
    else: raise fw.Error("API/database health did not become ready")
    task_id=None
    try:
        marker="CI smoke "+secrets.token_hex(5)
        _,task=http("/api/tasks","POST",{"title":marker}); task_id=task["id"]
        _,rows=http("/api/tasks")
        fw.ensure(any(r["id"]==task_id and r["title"]==marker for r in rows),"Database read failed")
        _,task=http("/api/tasks/"+str(task_id),"PATCH",{"done":True})
        fw.ensure(task["done"] is True,"Database update failed")
    finally:
        if task_id is not None: http("/api/tasks/"+str(task_id),"DELETE")
    print("Verified frontend, API, database and CRUD. Browse http://taskboard.localhost:8086/")

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("action",choices=["build","deploy","verify","rollback","cleanup"])
    p.add_argument("--skip-build",action="store_true")
    p.add_argument("--revision",type=int)
    p.add_argument("--yes",action="store_true")
    args=p.parse_args()
    args.context=os.getenv("FRAMEWORK_CONTEXT","kind-dev-cluster")
    args.network=os.getenv("KIND_NETWORK","kind")
    for cmd in ("docker","kind","kubectl","helm","curl"): fw.ensure(shutil.which(cmd),"Missing "+cmd)
    with fw.lock():
        f=fw.Framework(args)
        f.guard_alb()
        if args.action=="build": build(f); return
        if args.action=="deploy":
            f.check_config(APP,{"route":{"host":ROUTE},"service":{"nodePort":None}})
            f.owned(APP,"helm",create=True)
            guard_release(f)
            ensure_secret(f)
            images=fingerprints() if args.skip_build else build(f)
            opts=["--set-string","frontend.image="+images["frontend"],"--set-string","backend.image="+images["backend"]]
            f.h("lint",CHART,*opts)
            f.h("upgrade","--install",APP,CHART,"-n",NS,*opts,"--atomic","--wait","--timeout","8m","--history-max","10")
            f.refresh(); smoke(f)
        else:
            f.owned(APP,"helm")
            exists=guard_release(f)
            if args.action=="cleanup":
                fw.ensure(args.yes,"Pass --yes to uninstall Taskboard")
                if exists: f.cleanup(APP)
                else: f.refresh()
                print("Database PVC and Secret intentionally retained. Namespace retained.")
            elif args.action=="verify":
                fw.ensure(exists,"Taskboard release not found")
                smoke(f)
            elif args.action=="rollback":
                fw.ensure(exists and args.revision and args.revision>0,"Specify an existing positive --revision")
                f.check_config(APP,{"route":{"host":ROUTE},"service":{"nodePort":None}})
                f.h("rollback",APP,str(args.revision),"-n",NS,"--wait","--timeout","8m")
                f.refresh(); smoke(f)
if __name__=="__main__":
    try: main()
    except (fw.Error,OSError,ValueError,KeyError) as e:
        print("ERROR:",e,file=sys.stderr); sys.exit(1)
