import argparse,json,sys,html
from pathlib import Path
from datetime import datetime,timezone
def stamp(): return datetime.now(timezone.utc).isoformat()
def read(p,d=None):
 if not p.is_file(): return d
 try:return json.loads(p.read_text(encoding="utf-8"))
 except Exception as e: raise ValueError(str(e))
def write(p,x):
 p.parent.mkdir(parents=True,exist_ok=True);p.write_text(json.dumps(x,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
def rp(w):return w.resolve()/".tasds-factory"/"factory.json"
def load(w):
 x=read(rp(w))
 if not isinstance(x,dict):raise ValueError("Run init first")
 x.setdefault("projects",[]);x.setdefault("agents",[]);return x
def tasks(p):
 out=[]
 for f in sorted((Path(p["path"])/".tasds/tasks").glob("TASK-*.json")):
  t=read(f)
  if not isinstance(t,dict) or "task_id" not in t:raise ValueError("Invalid task "+str(f))
  e=read(Path(p["path"])/".tasds/evidence"/(t["task_id"]+".json"),{})
  out.append((t,e if isinstance(e,dict) else {}))
 return out
def portfolio(w):
 x=load(w);ps=[]
 for p in x["projects"]:
  ts=tasks(p);ps.append({"project_id":p["project_id"],"path":p["path"],"task_count":len(ts),"evidenced_task_count":sum(bool(e) for t,e in ts)})
 return {"generated_at":stamp(),"project_count":len(ps),"agent_count":len(x["agents"]),"projects":ps,"agents":x["agents"],"limitations":["Evidence file presence is not G4/G5 PASS.","Registered rates are not actual billing; no task hours are collected.","No model calls, dispatch, or code execution in this version."]}
def plan(w):
 x=load(w);agents=[a for a in x["agents"] if a.get("status","active")=="active"];loads={a["agent_id"]:0 for a in agents};rows=[]
 for p in x["projects"]:
  if p.get("status","active")!="active":continue
  ts=tasks(p);done={t["task_id"] for t,e in ts if e}
  for t,e in ts:
   if e:continue
   base={"assignment_id":p["project_id"]+":"+t["task_id"],"project_id":p["project_id"],"task_id":t["task_id"],"title":t.get("title",""),"owner_role":t.get("owner_role")}
   if any(d not in done for d in t.get("depends_on",[])):rows.append({**base,"status":"BLOCKED_DEPENDENCY"});continue
   cs=[a for a in agents if a["role"]==t.get("owner_role") and loads[a["agent_id"]]<a["max_concurrency"]]
   cs.sort(key=lambda a:(loads[a["agent_id"]]/a["max_concurrency"],a["hourly_cost_usd"],a["agent_id"]))
   if not cs:rows.append({**base,"status":"UNASSIGNED"});continue
   a=cs[0];loads[a["agent_id"]]+=1;rows.append({**base,"status":"RECOMMENDED","recommended_agent_id":a["agent_id"],"candidate_agent_ids":[z["agent_id"] for z in cs]})
 result={"plan_version":"1.0","generated_at":stamp(),"dispatch_enabled":False,"human_approval_required":True,"assignments":rows,"workload":loads}
 out=w.resolve()/".tasds-factory/assignment-plan.json";write(out,result);return result,out
def approve(w,aid,who,confirm):
 if confirm!="APPROVE "+aid:raise ValueError("Exact confirmation phrase required")
 p=w.resolve()/".tasds-factory/assignment-plan.json";x=read(p)
 a=next((z for z in x.get("assignments",[]) if z["assignment_id"]==aid),None) if x else None
 if not a or a["status"]!="RECOMMENDED":raise ValueError("Only RECOMMENDED assignments can be approved")
 a.update({"status":"APPROVED","approved_by":who,"approved_at":stamp()});write(p,x)
 with (p.parent/"approvals.jsonl").open("a",encoding="utf-8") as f:f.write(json.dumps({"assignment_id":aid,"approver":who,"approved_at":a["approved_at"]})+"\n")
 return a
def page(r):
 cards="".join("<article><h2>"+html.escape(p["project_id"])+"</h2><p>"+str(p["evidenced_task_count"])+"/"+str(p["task_count"])+" tasks evidenced</p><small>"+html.escape(p["path"])+"</small></article>" for p in r["projects"])
 return "<!doctype html><meta charset=utf-8><title>TASDS Factory</title><h1>TASDS Factory Control Center</h1><p>"+str(r["project_count"])+" projects · "+str(r["agent_count"])+" agents</p>"+cards+"<p>"+html.escape(" ".join(r["limitations"]))+"</p>"
def main():
 q=argparse.ArgumentParser();s=q.add_subparsers(dest="cmd",required=True)
 for n in ("init","report","dashboard","plan"):
  z=s.add_parser(n);z.add_argument("--workspace-dir",type=Path,required=True)
 z=s.add_parser("register-project");z.add_argument("--workspace-dir",type=Path,required=True);z.add_argument("--project-dir",type=Path,required=True);z.add_argument("--project-id",required=True)
 z=s.add_parser("register-agent");z.add_argument("--workspace-dir",type=Path,required=True);z.add_argument("--agent-json",type=Path,required=True)
 z=s.add_parser("approve");z.add_argument("--workspace-dir",type=Path,required=True);z.add_argument("--assignment-id",required=True);z.add_argument("--approver",required=True);z.add_argument("--confirm",required=True)
 a=q.parse_args()
 try:
  if a.cmd=="init":
   p=rp(a.workspace_dir)
   if p.exists():raise ValueError("Already initialized")
   write(p,{"schema_version":"1.0","projects":[],"agents":[],"policies":{"auto_dispatch":False,"human_approval_required":True}});print(p)
  elif a.cmd=="register-project":
   x=load(a.workspace_dir);p=a.project_dir.resolve()
   if not (p/".tasds/tasks").is_dir():raise ValueError("Missing .tasds/tasks")
   if any(z["project_id"]==a.project_id for z in x["projects"]):raise ValueError("Duplicate project ID")
   x["projects"].append({"project_id":a.project_id,"path":str(p),"status":"active"});write(rp(a.workspace_dir),x)
  elif a.cmd=="register-agent":
   x=load(a.workspace_dir);z=read(a.agent_json,{})
   need=("agent_id","role","capabilities","provider","model","max_concurrency","hourly_cost_usd")
   if any(k not in z for k in need):raise ValueError("Incomplete agent profile")
   if any(v["agent_id"]==z["agent_id"] for v in x["agents"]):raise ValueError("Duplicate agent ID")
   if not isinstance(z["max_concurrency"],int) or z["max_concurrency"]<1 or z["hourly_cost_usd"]<0:raise ValueError("Invalid capacity or rate")
   z["status"]="active";x["agents"].append(z);write(rp(a.workspace_dir),x)
  elif a.cmd=="plan":r,p=plan(a.workspace_dir);print(str(len(r["assignments"]))+" assignments: "+str(p))
  elif a.cmd=="approve":print(json.dumps(approve(a.workspace_dir,a.assignment_id,a.approver,a.confirm),ensure_ascii=False))
  else:
   r=portfolio(a.workspace_dir);p=a.workspace_dir.resolve()/".tasds-factory";write(p/"portfolio-report.json",r)
   if a.cmd=="dashboard":(p/"index.html").write_text(page(r),encoding="utf-8")
   print(p/("index.html" if a.cmd=="dashboard" else "portfolio-report.json"))
  return 0
 except (OSError,ValueError,TypeError) as e:print("TASDS factory: ERROR "+str(e),file=sys.stderr);return 2
if __name__=="__main__":raise SystemExit(main())
