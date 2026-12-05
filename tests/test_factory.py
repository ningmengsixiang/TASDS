import json,sys,tempfile,unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
import factory
class T(unittest.TestCase):
 def setUp(self):
  self.d=tempfile.TemporaryDirectory();self.w=Path(self.d.name);(self.w/".tasds-factory").mkdir()
  factory.write(factory.rp(self.w),{"projects":[],"agents":[]})
  self.p=self.w/"p";(self.p/".tasds/tasks").mkdir(parents=True)
  (self.p/".tasds/tasks/TASK-001.json").write_text(json.dumps({"task_id":"TASK-001","owner_role":"backend","depends_on":[]}))
  x=factory.load(self.w);x["projects"].append({"project_id":"P","path":str(self.p)});x["agents"].append({"agent_id":"A","role":"backend","capabilities":[],"provider":"local","model":"mock","max_concurrency":1,"hourly_cost_usd":1});factory.write(factory.rp(self.w),x)
 def tearDown(self):self.d.cleanup()
 def test_plan(self):self.assertEqual(factory.plan(self.w)[0]["assignments"][0]["status"],"RECOMMENDED")
 def test_approve(self):
  factory.plan(self.w)
  with self.assertRaises(ValueError):factory.approve(self.w,"P:TASK-001","boss","no")
  self.assertEqual(factory.approve(self.w,"P:TASK-001","boss","APPROVE P:TASK-001")["status"],"APPROVED")
 def test_dependency(self):
  p=self.p/".tasds/tasks/TASK-001.json";x=json.loads(p.read_text());x["depends_on"]=["TASK-000"];p.write_text(json.dumps(x))
  self.assertEqual(factory.plan(self.w)[0]["assignments"][0]["status"],"BLOCKED_DEPENDENCY")
 def test_html_escape(self):
  x=factory.portfolio(self.w);x["projects"][0]["project_id"]="<script>"
  self.assertIn("&lt;script&gt;",factory.page(x))
if __name__=="__main__":unittest.main()
