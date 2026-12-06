# ASDS-012：TASDS 工厂 Agent 派发与执行证据规范

**版本：** 1.0  
**适用范围：** 使用 TASDS 1.7 工厂注册中心和 TASDS 项目 Runtime 的组织。

## 1. 目标

本规范规定从工厂分配审批到项目 Runtime 执行的受控连接。工厂负责任务与 Agent 绑定、人工批准、派发状态和组合审计；每个项目的 Runtime 负责调用本地可信适配器、隔离 Git 工作区、核验提交并审计 G4/G5。

## 2. Agent 配置

Agent Profile 可包含 `adapter_executable`，也可在登记后绑定适配器：

~~~bash
python3 scripts/factory.py bind-adapter --workspace-dir ./factory-workspace --agent-id backend-01 --adapter-executable /absolute/path/to/agent-adapter
~~~

路径必须是绝对路径且为可执行文件。该值只用于确认“审批选择的 Agent”与“项目 Runtime 实际调用的适配器”一致。Provider/模型标识不代表已连接其云端 API。

工厂注册文件不得保存 API Key、Token、密码、Cookie、私钥或其他凭据。Runtime 适配器的凭据应由宿主机安全机制管理，或由受限环境注入；不要将密钥写进仓库、命令参数或 Agent Profile。

## 3. 项目 Runtime 准备

对每个登记项目分别初始化 Runtime：

~~~bash
python3 scripts/runtime.py init --project-dir ../project-a
~~~

由项目负责人审查并配置 `.tasds/runtime/runtime.json`：
- `execution.enabled` 必须由负责人显式设为 `true`；
- `execution.adapter.executable` 必须与审批 Agent Profile 的 `adapter_executable` 完全一致；
- `execution.adapter.args` 只能包含经审查的非机密参数；
- 环境变量必须保持最小 allowlist；
- 配置完成后运行 `python3 scripts/runtime.py prepare --project-dir ../project-a`。

Runtime 的基线分支、TASK 合同指纹、依赖、worktree、路径范围和证据门禁仍按 ASDS-008 执行。

## 4. 审批与派发流程

先生成分配建议，再明确绑定 Agent 并审批：

~~~bash
python3 scripts/factory.py plan --workspace-dir ./factory-workspace
python3 scripts/factory.py approve --workspace-dir ./factory-workspace --assignment-id PROJECT-A:TASK-001 --agent-id backend-01 --approver owner --confirm "APPROVE PROJECT-A:TASK-001"
~~~

先进行无执行预览：

~~~bash
python3 scripts/factory.py dispatch --workspace-dir ./factory-workspace --assignment-id PROJECT-A:TASK-001
~~~

真实派发前还必须领取协作租约：

~~~bash
python3 scripts/collaboration.py claim --workspace-dir ./factory-workspace --assignment-id PROJECT-A:TASK-001 --agent-id backend-01
~~~

将返回的 claim token 安全存入会话环境变量（例如 `TASDS_CLAIM_TOKEN`），不能提交到仓库或日志。真正执行需要单独的逐任务确认和 claim token：

~~~bash
python3 scripts/factory.py dispatch --workspace-dir ./factory-workspace --assignment-id PROJECT-A:TASK-001 --agent-id backend-01 --claim-token "$TASDS_CLAIM_TOKEN" --execute --confirm "DISPATCH PROJECT-A:TASK-001 TO backend-01"
~~~

工厂层检查 assignment 必须已批准、Agent 必须仍然 active、角色必须匹配、Agent 适配器路径必须与项目 Runtime 配置一致。随后由工厂调用项目 Runtime 的现有执行入口。Runtime 仍要求执行开关、真实适配器、Git 工作区清洁、依赖集成和 G4/G5 证据审计。

## 5. 状态机与事件

分配状态包括：
- `RECOMMENDED`：规划建议，尚未批准；
- `APPROVED`：负责人已将任务分配给指定 Agent；
- `RUNNING`：工厂已开始调用项目 Runtime；
- `SUCCEEDED`：Runtime 返回成功，且 G4/G5 均通过；
- `BLOCKED_GATES`：适配器执行结束，但 G4 或 G5 未通过；
- `FAILED`：派发或 Runtime 执行异常；
- `UNASSIGNED` / `BLOCKED_DEPENDENCY`：没有合适 Agent 或上游条件不满足。

事件追加写入 `.tasds-factory/dispatch-events.jsonl`。该文件用于排查和本地审计，不是签名日志或防篡改审计系统。Runtime G4/G5 通过后，1.9 默认还需经 ASDS-013 定义的独立 QA/Security 复核，才可标记工厂任务 SUCCEEDED。执行成功不自动合并、不发布、不部署。

## 6. 安全、并发与责任边界

1. 自动派发保持关闭；本版本必须人工审批并逐 TASK 给出执行确认。
2. 单个工厂工作区使用派发锁，本版本一次仅执行一个派发命令；Agent Profile 的 max_concurrency 只参与计划容量，不代表已经实现并发 Worker。
3. 项目 Runtime 继续逐 TASK 建立 Git worktree。Git worktree 不是 OS 安全沙箱；应使用低权限专用账户、容器/VM、网络出站限制和短期凭据。
4. Runtime Adapter Response 是外部系统回执，不是密码学证明。Runtime 验证 Git 元数据和证据结构，但不读取证据 URL 内容、不证明审查者身份，也不亲自运行 TASK 测试命令。
5. 失败或 G4/G5 阻塞时保留现场，修复任务与证据后由负责人重新规划审批；不得自动删除分支或工作区。
6. 工厂层不调用特定模型厂商 API。任何 Provider 接入都必须通过经过审查的 Adapter Protocol 实现。

## 7. 与协作引擎的关系

1.9 以上工厂工作区由 ASDS-013 协作租约、共享资源锁、复核角色和人工重试策略补充本规范。真实 dispatch 必须持有有效 claim token；租约失效、角色不匹配或资源冲突均应拒绝派发。

## 8. 最小验收

- 未批准任务不可派发；
- Agent 未绑定 Adapter、被禁用或角色不匹配时拒绝执行；
- 项目 Runtime 未启用或 Adapter 路径不一致时拒绝执行；
- 无执行预览不创建 worktree；
- 实际执行要求精确确认，且只调用现有 Runtime；
- 成功状态必须来自 Runtime 的 G4/G5 双门禁；
- 超时、异常或门禁失败被记录，不被标记为成功；
- 不在工厂注册文件和事件日志中记录凭据；
- CI 覆盖审批、配置匹配、Dry-run 与端到端模拟 Adapter 执行。
