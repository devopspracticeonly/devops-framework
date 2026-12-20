"""College three-tier deployment; run from the existing framework checkout."""
import argparse, hashlib, json, os, secrets, shutil, sys, urllib.request, urllib.error, time
from pathlib import Path
HERE=Path(__file__).resolve().parent
ROOT=HERE.parent
sys.path.insert(0,str(ROOT/"scripts"))
try: import framework as fw
except ImportError: raise SystemExit("Place the college folder inside the existing devops-framework root.")
APP="college"
NS="df-college"
SECRET="college-db-credentials"
PVC="data-college-db-0"
MARK="college.local/managed"
CHART=ROOT/"helm/college-chart"
ROUTE="college.localhost"

def fingerprints():
    out={}
    for part,name in (("frontend","college-ui"),("backend","college-api")):
        h=hashlib.sha256()
        for path in sorted((ROOT/"applications"/part/"college").iterdir()):
            if path.is_file():
                h.update(path.name.encode()); h.update(path.read_bytes())
        out[part]=name+":"+h.hexdigest()[:16]
    return out

def guard_release(f):
    releases=f.list_releases(NS)
    for r in releases:
        if r["name"]==APP:
            fw.ensure(r["chart"].startswith("college-"),"Foreign Helm release named college")
    for kind,name in (("deployment",APP),("deployment","college-api"),("service",APP),("service","college-api"),("service","college-db"),("statefulset","college-db")):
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
        spec={"apiVersion":"v1","kind":"Secret","metadata":{"name":SECRET,"namespace":NS,"labels":{MARK:"true",fw.OWNER:f.id}},"type":"Opaque","stringData":{"POSTGRES_USER":"college","POSTGRES_DB":"college","POSTGRES_PASSWORD":secrets.token_urlsafe(32)}}
        f.k("create","-f","-",data=json.dumps(spec))

def build(f):
    images=fingerprints()
    for part,tag in images.items():
        fw.run("docker","build","-t",tag,ROOT/"applications"/part/"college")
        fw.run("kind","load","docker-image",tag,"--name",f.cluster)
    return images

def http(path,method="GET",body=None,cookie=None,expected=(200,201,204)):
    headers={"Host":ROUTE,"Content-Type":"application/json","X-College-Request":"1"}
    if cookie:headers["Cookie"]=cookie
    req=urllib.request.Request("http://127.0.0.1:8086"+path,method=method,data=json.dumps(body).encode() if body is not None else None,headers=headers)
    try:res=urllib.request.build_opener(urllib.request.ProxyHandler({})).open(req,timeout=20)
    except urllib.error.HTTPError as e:res=e
    with res:
        fw.ensure(res.status in expected,f"{method} {path} returned HTTP {res.status}")
        raw=res.read()
        return json.loads(raw) if raw else None,(res.headers.get("Set-Cookie") or "").split(";",1)[0]

CREDENTIALS=ROOT/"runtime/college-demo-credentials.json"
ROLLS=("CS24001","CS24002","CS24003")

def seed_demo(f):
    if not CREDENTIALS.exists():
        count=f.k("-n",NS,"exec","deployment/college-api","--","python","app.py","seed-status",capture=True)
        fw.ensure(count=="0","Existing students but local credentials file missing. Recover original runtime file; will not reset passwords.")
        data={roll:secrets.token_urlsafe(18) for roll in ROLLS}
        fd=os.open(str(CREDENTIALS),os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600)
        with os.fdopen(fd,"w",encoding="utf-8") as out:json.dump(data,out,indent=2);out.write("\n")
    data=json.loads(CREDENTIALS.read_text(encoding="utf-8"))
    fw.ensure(set(data)==set(ROLLS),"Invalid local demo credentials file")
    f.k("-n",NS,"exec","-i","deployment/college-api","--","python","app.py","seed",data=json.dumps(data))
    print("Demo credentials are in runtime/college-demo-credentials.json (private, not printed).")

def smoke(f):
    f.verify(APP)
    f.k("-n",NS,"rollout","status","deployment/college-api","--timeout=180s")
    f.k("-n",NS,"rollout","status","statefulset/college-db","--timeout=180s")
    for _ in range(15):
        try:
            health,_=http("/api/health")
            if health.get("database")=="connected":break
        except (OSError,ValueError,fw.Error):pass
        time.sleep(2)
    else:raise fw.Error("API/database health did not become ready")
    http("/api/results",expected=(401,))
    fw.ensure(CREDENTIALS.exists(),"Local demo credentials missing")
    credentials=json.loads(CREDENTIALS.read_text(encoding="utf-8"))
    profiles=[];mark_sets=[]
    for roll in ROLLS[:2]:
        user,cookie=http("/api/login","POST",{"roll":roll,"password":credentials[roll]})
        fw.ensure(cookie and user["roll"]==roll,"Login or session failed")
        try:
            profile,_=http("/api/me",cookie=cookie)
            marks,_=http("/api/results?roll="+(ROLLS[1] if roll==ROLLS[0] else ROLLS[0]),cookie=cookie)
            fw.ensure(profile["roll"]==roll and len(marks)==15,"Student records did not match")
            profiles.append(profile);mark_sets.append(marks)
        finally:
            http("/api/logout","POST",cookie=cookie,expected=(204,))
        http("/api/results",cookie=cookie,expected=(401,))
    fw.ensure(profiles[0]["roll"]!=profiles[1]["roll"] and mark_sets[0]!=mark_sets[1],"Student data isolation check failed")
    print("Verified two student accounts, individual profiles, marks/attendance and logout. Browse http://college.localhost:8086/")

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("action",choices=["build","deploy","verify","rollback"])
    p.add_argument("--skip-build",action="store_true")
    p.add_argument("--revision",type=int)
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
            seed_demo(f)
            f.refresh(); smoke(f)
        else:
            f.owned(APP,"helm")
            exists=guard_release(f)
            if args.action=="verify":
                fw.ensure(exists,"College release not found")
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
