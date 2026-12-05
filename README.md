# TASDS — Turing AI Software Development Standard

TASDS（图灵 AI 软件开发标准）是一套面向 AI Agent 的、工具无关的软件交付标准与 Skill。目标是让 Agent 从需求澄清、文档生成、任务规划、编码、测试、验收到交付形成可追踪闭环。

## 核心原则
- 文档先行、需求可追踪、契约优先。
- Agent 可执行，但权限受控；破坏性操作、生产发布、敏感数据处理必须显式授权。
- 质量门禁不可绕过；失败必须记录、修复并复验。
- 不绑定特定模型、IDE、代码 Agent 或 CI 平台。
- 人类对范围、风险、发布和最终验收保留决策权。

## 仓库结构
- `standards/`：规范正文
- `templates/`：项目文档模板（功能架构、UI/UX、SDD、数据、API、安全/NFR、审查发布、验收）
- `skills/tasds/`：可复用 Agent Skill
- `examples/`：示例项目材料
- `scripts/`：轻量校验工具（python3 scripts/validate.py）

## 快速使用
1. 将 `skills/tasds/SKILL.md` 提供给支持 Skill/指令文件的 Agent。
2. 让 Agent 执行“项目初始化”，生成项目上下文和文档清单。
3. 完成需求、架构、接口、测试与验收文档后，按质量门禁进入编码。
4. 每个任务关联需求 ID、测试证据和提交记录。

## 校验\n\n在仓库根目录运行：python3 scripts/validate.py。该脚本仅检查模板/Skill 基础完整性，不替代 G0-G6 项目质量门禁。\n\n## 版本
当前：TASDS 1.0.0（初始基线）。详见 `standards/ASDS-001.md`。

## License
待项目维护者确认。
