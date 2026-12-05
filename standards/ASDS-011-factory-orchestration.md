# ASDS-011：TASDS 多项目软件工厂调度规范

## 目标
建立多项目注册、Agent 能力目录、任务分配建议、人工审批与组合视图。

## 初始化
~~~bash
python3 scripts/factory.py init --workspace-dir ./factory-workspace
python3 scripts/factory.py register-project --workspace-dir ./factory-workspace --project-dir ../project-a --project-id PROJECT-A
python3 scripts/factory.py register-agent --workspace-dir ./factory-workspace --agent-json agent-profile.json
python3 scripts/factory.py plan --workspace-dir ./factory-workspace
~~~

Agent profile 包含 agent_id、role、capabilities、provider、model、max_concurrency、hourly_cost_usd。不得存储 API Key 或密码。

## 调度与审批
按 TASK owner_role 匹配 Agent，按计划负载率、登记费率排序。上游依赖未发现 evidence 文件时阻止分配。只有 RECOMMENDED 可人工审批：
~~~bash
python3 scripts/factory.py approve --workspace-dir ./factory-workspace --assignment-id PROJECT-A:TASK-001 --approver owner --confirm "APPROVE PROJECT-A:TASK-001"
~~~

## 组合视图
~~~bash
python3 scripts/factory.py report --workspace-dir ./factory-workspace
python3 scripts/factory.py dashboard --workspace-dir ./factory-workspace
~~~

## 边界
自动派发关闭；本版不调用模型、不执行代码。证据文件存在不等于 G4/G5 通过。登记费率不等于实际账单，未采集工时不能计算毛利。审批日志是本地追加记录，不是防篡改审计。
