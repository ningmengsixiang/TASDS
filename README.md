# TASDS — Turing AI Software Development Standard

TASDS（图灵 AI 软件开发标准）是一套面向 AI Agent 的、工具无关的软件交付标准。它把需求澄清、资料分析、文档编排、任务拆分、受控 Agent 开发、测试、代码审查、验收和发布治理连接为可追踪闭环。

## 核心原则

- 文档先行、需求可追踪、契约优先。
- Agent 可执行，但权限受控；变更范围通过 TASK 合同约束。
- 自动化结果和语义判断分离；失败必须记录、修复并复验。
- 不绑定特定模型、IDE、代码 Agent 或 CI 平台。
- 人类对范围、风险、发布和最终验收保留决策权。
- 工具不执行 TASK 中任意 shell 命令，不把模型自述当作真实测试证据。

## 仓库结构

- standards/：TASDS 规范正文（ASDS-001 至 ASDS-011）
- templates/：项目上下文、PRD、架构、UX、SDD、数据/API、安全、TASK、测试、执行证据和验收模板
- skills/tasds/SKILL.md：完整工程编排 Skill
- skills/tasds/agent-roles.json：专业 Agent 角色目录
- scripts/generate.py：项目文档包生成器
- scripts/orchestrate.py：REQ 追踪审计和 G1-G3 结构门禁
- scripts/engine.py：TASK 依赖规划、文件范围约束和 G4/G5 证据审计
- scripts/runtime.py：受控 Agent Runtime、适配器调用、隔离 Git worktree 和执行证据采集
- scripts/quality.py：事件、Token/成本汇总、交付证据指数、风险分级和修复清单
- scripts/control_center.py：项目阶段、Agent 任务、质量门禁与运行观测的静态控制台
- scripts/factory.py：多项目注册、Agent 资源目录、任务分配建议、人工审批与工厂组合控制台
- schemas/：任务与执行证据 JSON Schema
- tests/：生成器、需求追踪和执行引擎单元测试
- .github/workflows/quality.yml：GitHub Actions
- examples/sample-project/：生成器和端到端任务示例

## 快速使用

### 1. 生成项目文档

~~~bash
python3 scripts/generate.py --config path/to/project.json --output docs/tasds
python3 scripts/validate.py --project-dir docs/tasds
~~~

Profile：minimal、web-app、api-service、ai-agent、standard。生成文件初始为草稿，默认不覆盖已有内容。

### 2. 编排需求追踪

PRD 使用独立标题定义 REQ-001 并列出 AC-001。设计、任务、测试与验收文档引用同一 REQ ID。

~~~bash
python3 scripts/orchestrate.py audit --project-dir docs/tasds --gate G3
~~~

### 3. 定义机器可读 TASK

在项目根目录创建：

~~~text
.tasds/tasks/TASK-001.json
.tasds/tasks/TASK-002.json
~~~

每项任务要声明 owner_role、依赖、REQ、AC、必需 TEST、allowed_paths 和 forbidden_paths。格式见 schemas/task.schema.json 与 templates/engineering/task-contract.md。

### 4. 生成 Agent 执行队列

~~~bash
python3 scripts/engine.py plan --project-dir .
~~~

输出 EXECUTION-PLAN.md 和 .tasds/execution-plan.json。拓扑 Wave 表示可评估并行，不代表一定安全并行；还须检查文件范围和共享资源冲突。

### 5. 回写真实执行证据并审计

执行 Agent/CI 完成 TASK 后，按 schemas/evidence.schema.json 写入：

~~~text
.tasds/evidence/TASK-001.json
~~~

随后运行：

~~~bash
python3 scripts/engine.py audit --project-dir .
python3 scripts/engine.py audit --project-dir . --gate G4
python3 scripts/engine.py audit --project-dir . --gate G5
~~~

G4 检查 commit、分支、修改路径和审查证据；G5 检查必需测试和 AC 验收证据。缺失或失败均会阻塞门禁。

### 6. 受控 Agent Runtime（1.4.0）

Runtime 默认只做 Dry-run。先初始化配置并准备任务：

~~~bash
python3 scripts/runtime.py init --project-dir .
python3 scripts/runtime.py prepare --project-dir .
python3 scripts/runtime.py dispatch --project-dir . --task-id TASK-001
~~~

配置 `.tasds/runtime/runtime.json` 中经过审查的适配器绝对路径和参数。默认 `execution.enabled=false`；启用后仍须逐 TASK 明确确认：

~~~bash
python3 scripts/runtime.py dispatch --project-dir . --task-id TASK-001 --execute --confirm "RUN TASK-001"
python3 scripts/runtime.py status --project-dir .
~~~

适配器协议见 `templates/engineering/agent-adapter-contract.md`，配置示例见 `templates/engineering/runtime-config.example.json`。Runtime 创建独立 Git worktree，核对实际分支、提交、工作区干净状态和文件差异，再执行 G4/G5 审计。

### 7. Agent 质量与运行观测（1.5.0）

Runtime 会把任务生命周期写入 .tasds/runtime/events.jsonl。适配器可以在回执中提供 provider、model、Token、费用与模型耗时；未上报数据保持未知，不会按 0 计算。

生成项目质量报告和修复清单：

~~~bash
python3 scripts/quality.py report --project-dir .
python3 scripts/quality.py report --project-dir . --strict
~~~

输出 QUALITY-REPORT.md、QUALITY-REPAIR-PLAN.md 和 .tasds/quality-report.json。100 分表示交付证据成熟度完整，不代表代码无缺陷。风险等级来自 G4/G5 阻塞和任务路径范围等已知信号，不代替 SAST、漏洞扫描和安全测试。

### 8. TASDS Control Center（1.6.0）

生成只读项目控制台：

~~~bash
python3 scripts/control_center.py build --project-dir . --output-dir artifacts/tasds-control-center
~~~

输出 `index.html` 和 `snapshot.json`。页面包含 G0–G6 阶段视图、TASK 队列、G4/G5 门禁、风险修复、Agent 事件、Token/成本和 REQ 追踪覆盖。使用本地浏览器打开 `artifacts/tasds-control-center/index.html`。页面是静态快照，数据变更后需重新生成。

G0 只展示项目上下文资料是否存在；G1–G3 来自需求追踪审计；G4–G5 来自执行证据审计；G6 始终保留人工批准，不从评分或其他门禁推断发布权限。控制台不触发 Agent 执行、代码写入、合并或部署。

## 9. TASDS Factory Orchestrator（1.7.0）

在工厂工作区登记项目与 Agent，并生成任务分配建议：

~~~bash
python3 scripts/factory.py init --workspace-dir ./factory-workspace
python3 scripts/factory.py register-project --workspace-dir ./factory-workspace --project-dir ../project-a --project-id PROJECT-A
python3 scripts/factory.py register-agent --workspace-dir ./factory-workspace --agent-json agent-profile.json
python3 scripts/factory.py plan --workspace-dir ./factory-workspace
python3 scripts/factory.py report --workspace-dir ./factory-workspace
python3 scripts/factory.py dashboard --workspace-dir ./factory-workspace
~~~

审批分配建议需显式确认：

~~~bash
python3 scripts/factory.py approve --workspace-dir ./factory-workspace --assignment-id PROJECT-A:TASK-001 --approver owner --confirm "APPROVE PROJECT-A:TASK-001"
~~~

本版只提供注册、规划与人工审批记录，不调用模型、不自动派发或执行代码。证据文件计数不等于 G4/G5 通过，登记费率不等于真实成本。详见 ASDS-011。

## 10. TASDS 工厂 Agent 受控派发（1.8.0）

先给 Agent Profile 绑定经过审查的适配器可执行文件：

~~~bash
python3 scripts/factory.py bind-adapter --workspace-dir ./factory-workspace --agent-id backend-01 --adapter-executable /absolute/path/to/agent-adapter
~~~

在目标项目初始化并配置 Runtime，确认 execution.enabled=true 且 Runtime Adapter 路径与 Agent Profile 完全一致，然后运行 runtime.py prepare。审批后先预览，再逐 TASK 派发：

~~~bash
python3 scripts/factory.py approve --workspace-dir ./factory-workspace --assignment-id PROJECT-A:TASK-001 --agent-id backend-01 --approver owner --confirm "APPROVE PROJECT-A:TASK-001"
python3 scripts/factory.py dispatch --workspace-dir ./factory-workspace --assignment-id PROJECT-A:TASK-001
python3 scripts/factory.py dispatch --workspace-dir ./factory-workspace --assignment-id PROJECT-A:TASK-001 --execute --confirm "DISPATCH PROJECT-A:TASK-001 TO backend-01"
~~~

只有 Runtime 返回 succeeded 且 G4/G5 均 PASS，工厂分配状态才会标为 SUCCEEDED。本版本串行派发，不自动合并、发布或部署。详见 ASDS-012。

## 自动化边界

engine.py 只规划任务并审计证据，不调用模型 API，也不执行 TASK 中的 shell 命令。runtime.py 只调用用户明确配置的适配器；真实执行必须同时启用配置、传入 --execute 和精确确认口令。Runtime 从 Git 提取分支、commit 和 changed_files，但不会验证证据 URL 内容、证明审查者身份或替代独立 CI 测试。Git worktree 不是 OS 安全沙箱。Runtime 不自动合并、发布或部署。G4/G5 PASS 仍不等于 G6 发布批准。

## 版本

当前版本：TASDS 1.8.0。新增基于项目 Runtime 的工厂级人工审批派发、Agent Adapter 绑定、派发状态和 G4/G5 结果回收。
