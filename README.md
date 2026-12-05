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

- standards/：TASDS 规范正文（ASDS-001 至 ASDS-007）
- templates/：项目上下文、PRD、架构、UX、SDD、数据/API、安全、TASK、测试、执行证据和验收模板
- skills/tasds/SKILL.md：完整工程编排 Skill
- skills/tasds/agent-roles.json：专业 Agent 角色目录
- scripts/generate.py：项目文档包生成器
- scripts/orchestrate.py：REQ 追踪审计和 G1-G3 结构门禁
- scripts/engine.py：TASK 依赖规划、文件范围约束和 G4/G5 证据审计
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

## 自动化边界

引擎只规划任务并校验结构化证据，不调用模型 API、不执行 TASK 中的 shell 命令、不自行拉取远端 Git diff、不验证证据 URL 内容，也不部署系统。测试需由用户授权的 Agent/CI 在项目环境实际执行。G4/G5 PASS 仍不等于 G6 发布批准。

## 版本

当前版本：TASDS 1.3.0。新增 TASK 执行契约、专业角色目录、依赖拓扑规划、文件变更范围校验和 G4/G5 执行证据审计。
