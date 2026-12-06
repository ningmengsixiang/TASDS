# ASDS-014：分布式 Agent 执行平台

## 目标与范围
TASDS 2.0 提供可持久化任务队列、Worker 注册、能力匹配、限时租约、心跳、事件日志和租约过期恢复。核心使用 Python 标准库 SQLite；不绑定模型供应商，不在队列层执行任意任务命令。

## 架构边界
- Queue 是调度控制面；Worker Adapter 是执行面。Adapter 必须通过既有 TASDS Runtime，遵循任务合同、路径限制和 G4/G5。
- SQLite WAL 适用于单主机/共享本地磁盘初期部署；不是跨主机分布式锁服务。多主机生产部署应迁移至 PostgreSQL 等具备事务与租约原子性的存储。
- 事件表提供按递增序号读取的持久事件流；本版本为轮询接口，不是 WebSocket/SSE 推送服务。
- 成本与质量沿用 Runtime 遥测和质量报告；本版本不推算缺失成本，不把 Adapter 自报金额当作账单核验值。

## 状态
queued → leased → succeeded | failed
租约过期：未耗尽最大尝试次数则回到 queued，否则 failed。失败回执在仍有尝试额度时重新入队。领取、心跳、完成和恢复均在 SQLite 写事务中完成。

## 安全要求
- Lease token 仅返回给领取者；数据库只保存 SHA-256 摘要。
- Worker 只能领取能力集合包含任务所需能力的任务。
- 领取和完成都校验 Worker、Token、状态及租约期限。
- 禁止把 API Key、系统提示词或用户数据放入事件 payload。
- 队列成功不等同于交付通过；最终交付必须由 Runtime 证据和 G4/G5 门禁确认，发布仍需人工批准。

## CLI
参见 docs/operations/distributed-execution-2.0.md。队列仅负责持久化和租约管理；本阶段不自动启动 Worker 进程，也不调用模型服务。
