# TASDS — Turing AI Software Development Standard

TASDS（图灵 AI 软件开发标准）是一套面向 AI Agent 的、工具无关的软件交付标准与 Skill。它把需求澄清、文档生成、任务规划、受控编码、测试、验收与交付连接为可追踪闭环。

## 核心原则

- 文档先行、需求可追踪、契约优先。
- Agent 可执行，但权限受控；破坏性操作、生产发布、敏感数据处理必须显式授权。
- 质量门禁不可绕过；失败必须记录、修复并复验。
- 不绑定特定模型、IDE、代码 Agent 或 CI 平台。
- 人类对范围、风险、发布和最终验收保留决策权。
- 文档包生成成功不代表需求已批准、质量门禁已通过或项目可发布。

## 仓库结构

- standards/：TASDS 规范正文（ASDS-001 至 ASDS-005）
- templates/：项目上下文、PRD、功能架构、UI/UX、SDD、数据、API、安全/NFR、任务、测试、审查发布和验收模板
- skills/tasds/SKILL.md：可复用 Agent Skill
- scripts/generate.py：项目文档包生成器（Python 标准库，无第三方依赖）
- scripts/validate.py：仓库和生成文档包校验工具
- tests/：生成器单元测试
- .github/workflows/quality.yml：GitHub Actions 持续集成
- examples/sample-project/：示例配置和生成说明

## 快速开始

### 1. 将 Skill 提供给 Agent

将 skills/tasds/SKILL.md 提供给支持 Skill/指令文件的 Agent，并要求其先声明执行模式、范围、权限和当前门禁。

### 2. 准备项目配置

复制并修改 examples/sample-project/project.json。至少填写：

- project_name：项目名称
- project_slug：小写 kebab-case 代号
- version：项目/迭代版本

配置中不要放入密码、令牌、私钥、生产数据或不必要的个人信息。

### 3. 生成文档包

在仓库根目录运行：

~~~bash
python3 scripts/generate.py --config path/to/project.json --output docs/tasds
~~~

Profile 可选：minimal、web-app、api-service、ai-agent、standard。也可通过 --profile web-app 覆盖配置文件中的 profile。默认不覆盖已存在文件；仅在检查目标内容并获得授权后使用 --force。

### 4. 补齐文档并通过门禁

生成的文档全部标记为草稿。继续完成项目上下文、PRD、架构、数据/API、安全/NFR、任务和测试，并按 ASDS-001 逐项确认 G0-G6。每项需求维护 REQ → Design/ADR → TASK → Code/PR → TEST → Acceptance 追踪链。

## 本地校验

~~~bash
python3 scripts/validate.py
python3 -m unittest discover -s tests -v
python3 scripts/generate.py --config examples/sample-project/project.json --output /tmp/tasds-sample
python3 scripts/validate.py --project-dir /tmp/tasds-sample
~~~

GitHub Actions 会在 push 和 pull request 时执行同一组基础检查。仓库 CI 通过只表示 TASDS 标准工具链的基础检查通过，不代表任何业务项目的 G0-G6 门禁通过。

## 规范版本

当前版本：TASDS 1.1.0。主要新增文档包生成器、项目配置约定、自动化测试、示例项目和 CI 校验。

## License

待项目维护者确认。
