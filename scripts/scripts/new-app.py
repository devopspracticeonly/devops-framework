import argparse, json
from framework import ROOT, app_name, config
p=argparse.ArgumentParser()
p.add_argument("--app",required=True,type=app_name)
p.add_argument("--image",required=True,help="Repository without tag")
p.add_argument("--tag",required=True)
p.add_argument("--replicas",type=int,default=2)
p.add_argument("--container-port",type=int,default=8080)
p.add_argument("--node-port",type=int)
p.add_argument("--health-path",default="/health")
p.add_argument("--host")
p.add_argument("--metrics",action="store_true")
a=p.parse_args()
f=ROOT/"applications"/a.app/"values.json"
if f.exists(): p.error("Application already exists; edit its values.json instead")
v={"replicaCount":a.replicas,"image":{"repository":a.image,"tag":a.tag,"pullPolicy":"IfNotPresent"},
   "containerPort":a.container_port,"service":{"port":80,"nodePort":a.node_port},
   "route":{"host":a.host or a.app+".localhost"},"health":{"path":a.health_path},
   "monitoring":{"enabled":a.metrics}}
f.parent.mkdir(parents=True,exist_ok=True)
with f.open("x",encoding="utf-8") as out: json.dump(v,out,indent=2); out.write("\n")
try: config(a.app,f)
except Exception:
    f.unlink()
    raise
print(f)
