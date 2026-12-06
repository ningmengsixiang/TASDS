import tempfile, unittest
from pathlib import Path
from scripts.worker_queue import Queue
class QueueTests(unittest.TestCase):
 def setUp(self):
  self.tmp=tempfile.TemporaryDirectory(); self.q=Queue(Path(self.tmp.name)/"q.db")
 def tearDown(self): self.tmp.cleanup()
 def test_claim_finish_and_event(self):
  self.q.register_worker("w",["python"],1); self.q.enqueue("T1","P1",{"capabilities":["python"]})
  item=self.q.claim("w",now=100); self.assertEqual(item["task_id"],"T1")
  self.assertEqual(self.q.finish("T1","w",item["lease_token"],"succeeded",now=101),"succeeded")
  self.assertEqual(self.q.status()[0]["status"],"succeeded"); self.assertGreaterEqual(len(self.q.events()),3)
 def test_capability_match(self):
  self.q.register_worker("w",["api"],1); self.q.enqueue("T1","P",{"capabilities":["python"]})
  self.assertIsNone(self.q.claim("w",now=100)); self.q.enqueue("T2","P",{"capabilities":["api"]})
  self.assertIsNotNone(self.q.claim("w",now=100))
 def test_expired_lease_exhausts_attempts(self):
  self.q.register_worker("w",["x"],1); self.q.enqueue("T","P",{"capabilities":["x"]},max_attempts=1)
  self.q.claim("w",lease_seconds=5,now=100); self.assertEqual(self.q.recover_expired(now=106),[("T","failed")])
 def test_token_and_expiry_enforced(self):
  self.q.register_worker("w",["x"]); self.q.enqueue("T","P",{"capabilities":["x"]}); item=self.q.claim("w",now=100)
  with self.assertRaises(ValueError): self.q.finish("T","w","wrong","succeeded",now=101)
  with self.assertRaises(ValueError): self.q.heartbeat("T","w",item["lease_token"],now=1000)
if __name__=="__main__": unittest.main()
