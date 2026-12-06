# ASDS-013：TASDS 多智能体协作引擎规范

**版本：** 1.0  
**适用范围：** TASDS 1.9.0 及以上多项目、多 Agent 协作工作区。

## 1. 目标与架构

协作引擎在工厂调度与单项目 Runtime 之间增加可审计的任务协作层：

1. **Factory Registry**：项目、Agent、角色、团队和 Adapter 目录。
2. **Task Planner**：依赖顺序、角色匹配、并发配额和任务分配建议。
3. **Collaboration Coordinator**：租约、领取、心跳、释放、路径/资源锁和跨角色交接。
4. **Runtime Adapter**：在独立 Git worktree 内执行指定 TASK。
5. **Review Gate**：独立 QA，以及必要的 Security、Architecture 或 Product 复核。
6. **Event Ledger**：记录领取、续租、交接、复核、重试和派发结果。
7. **Collaboration Board**：只读团队协作视图。

协作引擎不替代项目内的 REQ/AC/TASK/TEST 追踪，也不直接调用模型厂商 API。

## 2. 从 1.8 升级

已存在的 1.8 工厂目录需要显式初始化协作状态；新建 1.9 Factory 工作区由 `factory.py init` 自动初始化：

~~~bash
python3 scripts/collaboration.py init --workspace-dir ./factory-workspace
~~~

执行真实派发前，应先注册 QA Agent（默认必需）以及敏感任务需要的 Security Agent。

## 3. 角色与团队

角色目录见 `skills/tasds/agent-roles.json`。常用角色包括 product_manager、architect、backend、frontend、qa、security、devops 和 docs。

团队成员必须先在 Factory Registry 中注册，再执行：

~~~bash
python3 scripts/collaboration.py team-register --workspace-dir ./factory-workspace --team-json examples/factory-workspace/team-platform.example.json
~~~

团队是协作边界，不授予额外操作系统权限。TASK 可选指定 `team_id`；领取人必须属于该团队。

## 4. TASK 协作字段

除标准 TASK 合同字段外，1.9 支持：

- `team_id`：可选，限定可领取 Agent 的团队；
- `shared_resources`：可选，共享资源锁键，例如 `db:schema`、`api:public-contract`；
- `review_roles`：可选，任务完成后需要的独立复核角色；未指定时默认 `qa`；
- `security_review_required`：敏感任务标记，自动增加 security 复核角色。

领取租约按 `allowed_paths` 做保守重叠检测。两个任务写入范围重叠时，即使 Agent 配额充足，也不能同时领取。对于复杂 glob，算法可能保守阻塞，不会为了提高并行率而冒险放行。

## 5. 状态机

~~~text
DRAFT → PLANNED → RECOMMENDED → APPROVED
                               ↓
                            CLAIMED
                               ↓
                            RUNNING
                               ↓
                         G4/G5 passed
                               ↓
                         COLLAB_REVIEW
                         ↙           ↘
                  BLOCKED_REVIEW   SUCCEEDED
                       ↓
                  RETRY_APPROVED
                       ↓
                    APPROVED
~~~

分配计划位于 `.tasds-factory/assignment-plan.json`；租约和复核状态位于 `.tasds-factory/collaboration.json`；协作事件追加到 `.tasds-factory/collaboration-events.jsonl`。

只有项目 Runtime 的 G4/G5 PASS 且所有必需独立复核角色 APPROVE，任务才能进入 `SUCCEEDED`。QA 不得由实现该 TASK 的 Agent 自审。设置 `security_review_required=true` 时，security 复核必须通过。

## 6. 领取与租约协议

### 5.1 领取

~~~bash
python3 scripts/collaboration.py claim --workspace-dir ./factory-workspace --assignment-id PROJECT-A:TASK-001 --agent-id backend-01 --lease-seconds 900
~~~

命令输出一次性 claim token。状态文件只保存 Token 的 SHA-256，不保存原始 Token。真实派发必须把 Token 交给 Factory：

~~~bash
python3 scripts/factory.py dispatch --workspace-dir ./factory-workspace --assignment-id PROJECT-A:TASK-001 --agent-id backend-01 --claim-token "$TASDS_CLAIM_TOKEN"
~~~

实际执行还要增加 `--execute` 和精确确认口令。Dry-run 不创建 worktree；真实执行必须持有有效租约。

### 5.2 心跳、释放与过期

~~~bash
python3 scripts/collaboration.py heartbeat --workspace-dir ./factory-workspace --assignment-id PROJECT-A:TASK-001 --agent-id backend-01 --claim-token "$TASDS_CLAIM_TOKEN" --lease-seconds 900
python3 scripts/collaboration.py release --workspace-dir ./factory-workspace --assignment-id PROJECT-A:TASK-001 --agent-id backend-01 --claim-token "$TASDS_CLAIM_TOKEN"
~~~

租约默认 15 分钟，最大 60 分钟。过期租约会在后续领取操作中被回收。续租必须在当前有效租约内完成。不要把 claim token 写入日志、提交记录或公共聊天频道。

## 7. 共享资源锁与并发边界

- 每个活动领取记录锁定任务声明的 `shared_resources`。
- `allowed_paths` 使用保守范围重叠判断；冲突任务不能同时领取。
- 同一 Agent 活动租约数不得超过 `max_concurrency`。
- 同一任务同一时刻只能存在一个有效领取者。
- Factory 1.9 当前对实际 Runtime 派发使用工厂级互斥锁，避免并发写入共享派发计划；领取与准备可以并行，但 Adapter 执行仍是串行派发。Agent 的 max_concurrency 不代表已上线并行 Worker 池。
- 多机分布式协调、数据库锁和网络分区仲裁不在本地 JSON 实现范围内。

## 8. 跨角色交接与独立复核

交接命令：

~~~bash
python3 scripts/collaboration.py handoff --workspace-dir ./factory-workspace --assignment-id PROJECT-A:TASK-001 --from-agent-id backend-01 --to-agent-id qa-01 --summary "实现已提交，附接口测试和变更说明" --evidence-uri "https://ci.example/change/123"
~~~

交接记录工作交接关系和依据，不直接变更任务所有权或系统权限。

Runtime 的 G4/G5 PASS 后，默认进入 `COLLAB_REVIEW`。QA 或任务指定角色提交独立复核：

~~~bash
python3 scripts/collaboration.py review --workspace-dir ./factory-workspace --assignment-id PROJECT-A:TASK-001 --reviewer-agent-id qa-01 --decision approve --evidence-uri "https://ci.example/qa/123"
~~~

敏感任务可增加 security 复核。复核者必须是已登记且有效的 Agent，角色必须在必需复核角色中，并且不能是当前实现 Agent。拒绝结果会将任务置为 `BLOCKED_REVIEW`。

## 9. 失败恢复与重试

失败、G4/G5 阻塞或独立复核拒绝时，保留工作区、分支和日志。负责人先检查错误与旧证据，再显式批准下一次尝试：

~~~bash
python3 scripts/collaboration.py retry --workspace-dir ./factory-workspace --assignment-id PROJECT-A:TASK-001 --approver owner --note "已修复并复核上次失败原因" --confirm "RETRY PROJECT-A:TASK-001"
~~~

默认最多三次尝试，自动重试固定关闭。Runtime 每次重试创建新的分支与 worktree（例如 `tasds/TASK-001-retry-2`），旧分支保留；新尝试写入证据时归档旧证据。达到上限必须走人工例外流程，不提供跳过门禁的强制开关。

## 10. 协作看板与事件

~~~bash
python3 scripts/collaboration.py board --workspace-dir ./factory-workspace
~~~

输出 `collaboration-board.json` 与 `collaboration-board.html`，展示团队、任务状态、分配 Agent、有效领取租约、复核角色和交接数量。事件日志是本地追加记录，不是签名审计或防篡改账本；多人生产环境应迁移到具备身份认证、事务和备份保护的服务端存储。

## 11. 安全边界与验收

1. 原始凭据禁止进入 Factory Registry、Collaboration State、任务合同和事件日志。
2. Claim token 仅明文返回一次，状态文件只保存哈希。
3. 执行继续经过 Runtime 启用开关、逐 TASK 确认、Git worktree、路径审计和 G4/G5。
4. QA/Security 复核必须与实现 Agent 身份分离。
5. 重试必须人工批准，自动重试关闭，旧现场不自动删除。
6. 不自动合并、推送、部署、生产迁移或批准 G6。
7. CI 必须覆盖租约、过期回收、资源冲突、独立复核、拒绝、重试和端到端模拟 Adapter。
