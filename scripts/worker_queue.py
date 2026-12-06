#!/usr/bin/env python3
"""TASDS 2.0 durable worker queue. Standard-library SQLite; no model calls."""
from __future__ import annotations
import argparse, json, sqlite3, time, uuid, hashlib
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS workers(worker_id TEXT PRIMARY KEY, capabilities TEXT NOT NULL, max_concurrency INTEGER NOT NULL CHECK(max_concurrency>0), status TEXT NOT NULL DEFAULT 'active', heartbeat_at REAL NOT NULL);
CREATE TABLE IF NOT EXISTS tasks(task_id TEXT PRIMARY KEY, project_id TEXT NOT NULL, payload TEXT NOT NULL, status TEXT NOT NULL CHECK(status IN ('queued','leased','succeeded','failed','blocked')), attempts INTEGER NOT NULL DEFAULT 0, max_attempts INTEGER NOT NULL DEFAULT 3, worker_id TEXT, lease_token_hash TEXT, lease_until REAL, updated_at REAL NOT NULL);
CREATE INDEX IF NOT EXISTS task_ready ON tasks(status, updated_at);
CREATE TABLE IF NOT EXISTS events(seq INTEGER PRIMARY KEY AUTOINCREMENT, event_id TEXT UNIQUE NOT NULL, task_id TEXT, event_type TEXT NOT NULL, occurred_at REAL NOT NULL, payload TEXT NOT NULL);
"""
class Queue:
 def __init__(self,db_path):
  self.path=Path(db_path); self.path.parent.mkdir(parents=True,exist_ok=True)
  with self.connect() as c: c.executescript(SCHEMA)
 def connect(self):
  c=sqlite3.connect(self.path,timeout=30,isolation_level=None); c.row_factory=sqlite3.Row
  c.execute("PRAGMA journal_mode=WAL"); c.execute("PRAGMA foreign_keys=ON"); return c
 def event(self,c,task_id,kind,payload=None):
  c.execute("INSERT INTO events(event_id,task_id,event_type,occurred_at,payload) VALUES(?,?,?,?,?)",(str(uuid.uuid4()),task_id,kind,time.time(),json.dumps(payload or {},sort_keys=True)))
 def register_worker(self,worker_id,capabilities,max_concurrency=1):
  if not worker_id or max_concurrency<1: raise ValueError("worker_id and positive max_concurrency required")
  with self.connect() as c:
   c.execute("INSERT INTO workers VALUES(?,?,?,?,?) ON CONFLICT(worker_id) DO UPDATE SET capabilities=excluded.capabilities,max_concurrency=excluded.max_concurrency,status='active',heartbeat_at=excluded.heartbeat_at",(worker_id,json.dumps(sorted(set(capabilities))),max_concurrency,'active',time.time()))
   self.event(c,None,"worker.registered",{"worker_id":worker_id,"capabilities":capabilities})
 def enqueue(self,task_id,project_id,payload,max_attempts=3):
  if max_attempts<1: raise ValueError("max_attempts must be positive")
  with self.connect() as c:
   c.execute("INSERT INTO tasks(task_id,project_id,payload,status,max_attempts,updated_at) VALUES(?,?,?,?,?,?)",(task_id,project_id,json.dumps(payload,sort_keys=True),'queued',max_attempts,time.time()))
   self.event(c,task_id,"task.queued",{"project_id":project_id})
 def recover_expired(self,now=None):
  now=now or time.time(); recovered=[]
  with self.connect() as c:
   c.execute("BEGIN IMMEDIATE")
   for r in c.execute("SELECT task_id,attempts,max_attempts FROM tasks WHERE status='leased' AND lease_until<=?",(now,)).fetchall():
    status='queued' if r['attempts']<r['max_attempts'] else 'failed'
    c.execute("UPDATE tasks SET status=?,worker_id=NULL,lease_token_hash=NULL,lease_until=NULL,updated_at=? WHERE task_id=?",(status,now,r['task_id']))
    self.event(c,r['task_id'],"task.lease_expired",{"next_status":status}); recovered.append((r['task_id'],status))
   c.commit()
  return recovered
 def claim(self,worker_id,lease_seconds=900,now=None):
  if lease_seconds<1: raise ValueError("lease_seconds must be positive")
  now=now or time.time(); token=uuid.uuid4().hex
  with self.connect() as c:
   c.execute("BEGIN IMMEDIATE"); w=c.execute("SELECT * FROM workers WHERE worker_id=? AND status='active'",(worker_id,)).fetchone()
   if not w: c.rollback(); raise ValueError("worker not registered or inactive")
   active=c.execute("SELECT count(*) n FROM tasks WHERE worker_id=? AND status='leased' AND lease_until>?",(worker_id,now)).fetchone()['n']
   if active>=w['max_concurrency']: c.rollback(); return None
   caps=set(json.loads(w['capabilities'])); chosen=None
   for r in c.execute("SELECT * FROM tasks WHERE status='queued' ORDER BY updated_at,task_id").fetchall():
    if set(json.loads(r['payload']).get('capabilities',[])).issubset(caps): chosen=r; break
   if chosen is None: c.rollback(); return None
   until=now+lease_seconds
   c.execute("UPDATE tasks SET status='leased',worker_id=?,lease_token_hash=?,lease_until=?,attempts=attempts+1,updated_at=? WHERE task_id=?",(worker_id,hashlib.sha256(token.encode()).hexdigest(),until,now,chosen['task_id']))
   self.event(c,chosen['task_id'],"task.claimed",{"worker_id":worker_id,"lease_until":until}); c.commit()
   return {"task_id":chosen['task_id'],"project_id":chosen['project_id'],"payload":json.loads(chosen['payload']),"lease_token":token,"lease_until":until}
 def heartbeat(self,task_id,worker_id,lease_token,lease_seconds=900,now=None):
  now=now or time.time(); digest=hashlib.sha256(lease_token.encode()).hexdigest()
  with self.connect() as c:
   c.execute("BEGIN IMMEDIATE"); r=c.execute("SELECT * FROM tasks WHERE task_id=?",(task_id,)).fetchone()
   if not r or r['status']!='leased' or r['worker_id']!=worker_id or r['lease_token_hash']!=digest or r['lease_until']<=now: c.rollback(); raise ValueError("invalid or expired lease")
   until=now+lease_seconds; c.execute("UPDATE tasks SET lease_until=?,updated_at=? WHERE task_id=?",(until,now,task_id)); c.execute("UPDATE workers SET heartbeat_at=? WHERE worker_id=?",(now,worker_id))
   self.event(c,task_id,"task.heartbeat",{"worker_id":worker_id,"lease_until":until}); c.commit(); return until
 def finish(self,task_id,worker_id,lease_token,outcome,now=None):
  if outcome not in ('succeeded','failed'): raise ValueError("outcome must be succeeded or failed")
  now=now or time.time(); digest=hashlib.sha256(lease_token.encode()).hexdigest()
  with self.connect() as c:
   c.execute("BEGIN IMMEDIATE"); r=c.execute("SELECT * FROM tasks WHERE task_id=?",(task_id,)).fetchone()
   if not r or r['status']!='leased' or r['worker_id']!=worker_id or r['lease_token_hash']!=digest or r['lease_until']<=now: c.rollback(); raise ValueError("invalid or expired lease")
   status='queued' if outcome=='failed' and r['attempts']<r['max_attempts'] else outcome
   c.execute("UPDATE tasks SET status=?,worker_id=NULL,lease_token_hash=NULL,lease_until=NULL,updated_at=? WHERE task_id=?",(status,now,task_id))
   self.event(c,task_id,"task."+outcome,{"worker_id":worker_id,"next_status":status}); c.commit(); return status
 def status(self):
  with self.connect() as c: return [dict(r) for r in c.execute("SELECT task_id,project_id,status,attempts,max_attempts,worker_id,lease_until FROM tasks ORDER BY updated_at,task_id")]
 def events(self,after=0):
  with self.connect() as c: return [dict(r) for r in c.execute("SELECT * FROM events WHERE seq>? ORDER BY seq",(after,))]
def main():
 p=argparse.ArgumentParser(description=__doc__); p.add_argument('--db',default='.tasds-factory/queue.sqlite3'); s=p.add_subparsers(dest='cmd',required=True)
 s.add_parser('init')
 x=s.add_parser('worker-register'); x.add_argument('--worker-id',required=True); x.add_argument('--capability',action='append',default=[]); x.add_argument('--max-concurrency',type=int,default=1)
 x=s.add_parser('enqueue'); x.add_argument('--task-id',required=True); x.add_argument('--project-id',required=True); x.add_argument('--payload-json',required=True); x.add_argument('--max-attempts',type=int,default=3)
 x=s.add_parser('claim'); x.add_argument('--worker-id',required=True); x.add_argument('--lease-seconds',type=int,default=900)
 s.add_parser('recover'); s.add_parser('status'); x=s.add_parser('events'); x.add_argument('--after',type=int,default=0)
 a=p.parse_args(); q=Queue(a.db)
 if a.cmd=='worker-register': q.register_worker(a.worker_id,a.capability,a.max_concurrency)
 elif a.cmd=='enqueue': q.enqueue(a.task_id,a.project_id,json.loads(a.payload_json),a.max_attempts)
 elif a.cmd=='claim': print(json.dumps(q.claim(a.worker_id,a.lease_seconds),indent=2))
 elif a.cmd=='recover': print(json.dumps(q.recover_expired(),indent=2))
 elif a.cmd=='status': print(json.dumps(q.status(),indent=2))
 elif a.cmd=='events': print(json.dumps(q.events(a.after),indent=2))
 else: print(f"Queue initialized at {a.db}")
if __name__=='__main__': main()
