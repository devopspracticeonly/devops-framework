import argparse,json
from pathlib import Path
from framework import values,config
p=argparse.ArgumentParser(); p.add_argument("--app",required=True); p.add_argument("--image",required=True)
p.add_argument("--tag",required=True); p.add_argument("--output")
a=p.parse_args(); v=config(a.app); v["image"]["repository"]=a.image; v["image"]["tag"]=a.tag
dest=Path(a.output) if a.output else values(a.app)
dest.parent.mkdir(parents=True,exist_ok=True)
if dest == values(a.app):
    # CI validates proposed values before replacing the tracked file.
    tmp=dest.with_suffix(".tmp")
else:
    tmp=dest
tmp.write_text(json.dumps(v,indent=2)+"\n",encoding="utf-8")
config(a.app,tmp)
if tmp!=dest: tmp.replace(dest)
