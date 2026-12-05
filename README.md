# TASDS — Turing AI Software Development Standard

TASDS（图灵 AI 软件开发标准）是一套面向 AI Agent 的、工具无关的软件交付标准与 Skill。它把需求澄清、资料分析、文档编排、任务规划、受控编码、测试、验收与交付连接为可追踪闭环。

## 核心原则

- 文档先行、需求可追踪、契约优先。
- Agent 可执行，但权限受控；破坏性操作、生产发布、敏感数据处理必须显式授权。
- 质量门禁不可绕过；失败必须记录、修复并复验。
- 不绑定特定模型、IDE、代码 Agent 或 CI 平台。
- 人类对范围、风险、发布和最终验收保留决策权。
- 文档生成与自动审计不代表需求批准、代码正确或业务可发布。

## 仓库结构

- standards/：TASDS 规范正文（ASDS-001 至 ASDS-006）
- templates/：项目上下文、PRD、功能架构、UI/UX、SDD、数据、API、安全/NFR、任务、测试、审查发布和验收模板
- skills/tasds/SKILL.md：AI 文档编排与软件工程执行 Skill
- scripts/generate.py：按项目画像生成文档包
- scripts/orchestrate.py：REQ 追踪审计和 G1-G3 结构化门禁
- scripts/validate.py：仓库和文档包完整性校验
- tests/：生成器与编排审计单元测试
- .github/workflows/quality.yml：GitHub Actions 持续集成
- examples/sample-project/：示例配置和端到端追踪演示

## 快速开始

### 1. 提供 Skill

将 skills/tasds/SKILL.md 提供给支持 Skill/指令文件的 Agent。Agent 应读取用户资料和现有项目文档，先分析来源、事实、假设与待确认事项，再编写工程文档。

### 2. 准备项目配置

复制并修改 examples/sample-project/project.json。至少填写 project_name、project_slug（小写 kebab-case）和 version。不要填写密码、令牌、私钥、生产数据或不必要的个人信息。

### 3. 生成文档包

~~~bash
python3 scripts/generate.py --config path/to/project.json --output docs/tasds
~~~

Profile：minimal、web-app、api-service、ai-agent、standard。默认不覆盖已存在文件；仅在检查目标内容并获得授权后使用 --force。生成的文档均为草稿。

### 4. 完成需求编排与追踪审计

PRD 采用独立 REQ 标题，并为每项需求编写可测试 AC：

~~~markdown
### REQ-001 — 创建工单
- 来源/证据：访谈纪要第 2 节
- 优先级：P0
- 验收标准：
  - AC-001：给定有效标题，当用户提交时，则创建工单并返回唯一编号
~~~

下游设计、任务、测试和验收文档必须引用相同 REQ ID。运行：

~~~bash
python3 scripts/validate.py --project-dir docs/tasds
python3 scripts/orchestrate.py audit --project-dir docs/tasds
python3 scripts/orchestrate.py audit --project-dir docs/tasds --gate G3
~~~

审计报告写入 TRACEABILITY-AUDIT.md 和 .tasds-audit.json。若 G3 阻塞，修复需求到设计/任务/测试/验收的断链后重跑。

## 自动化与边界

CI 检查仓库结构、Python 单元测试、示例文档生成以及示例项目 G3 追踪审计。追踪审计只验证文档 ID 引用，不证明业务语义正确，也不读取代码 PR、真实测试日志或生产状态。G4-G6 必须以真实审查、测试、验收和人工发布授权为依据。

## 规范版本

当前版本：TASDS 1.2.0。新增 AI 文档编排工作流、REQ 追踪审计、G1-G3 自动结构门禁及端到端示例。
