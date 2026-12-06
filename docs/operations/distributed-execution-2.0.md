# TASDS 2.0 分布式执行快速上手

## 1. 初始化队列
```bash
python3 scripts/worker_queue.py --db .tasds-factory/queue.sqlite3 init
```

## 2. 登记 Worker 能力
```bash
python3 scripts/worker_queue.py --db .tasds-factory/queue.sqlite3 worker-register \
  --worker-id worker-python-01 --capability python --capability api --max-concurrency 2
```

## 3. 入队与领取
```bash
python3 scripts/worker_queue.py --db .tasds-factory/queue.sqlite3 enqueue \
  --task-id PROJECT-A:TASK-001 --project-id PROJECT-A \
  --payload-json '{"capabilities":["python"],"tasds_task_id":"TASK-001"}'
python3 scripts/worker_queue.py --db .tasds-factory/queue.sqlite3 claim --worker-id worker-python-01
```
领取结果含一次性 lease token。Worker 应将任务交给经过配置的 TASDS Runtime Adapter；不得直接把队列 payload 当作 shell 命令执行。

## 4. 心跳、完成和恢复
Python API 提供 Queue.heartbeat(...) 与 Queue.finish(...)；Worker 应在租约到期前续租。运维可运行：
```bash
python3 scripts/worker_queue.py --db .tasds-factory/queue.sqlite3 recover
python3 scripts/worker_queue.py --db .tasds-factory/queue.sqlite3 status
python3 scripts/worker_queue.py --db .tasds-factory/queue.sqlite3 events --after 0
```

## 5. 生产部署限制
本阶段是单主机持久化队列原型，不是完整分布式服务：无远程 Worker API、鉴权网关、WebSocket 推送、自动进程监督、模型厂商连接器或多主机 HA。SQLite 数据库需纳入备份和磁盘监控；生产多节点应先替换事务存储并进行故障演练。
