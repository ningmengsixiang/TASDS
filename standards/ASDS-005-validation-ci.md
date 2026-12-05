# ASDS-005：自动校验与持续集成规范

- 文档编号：ASDS-005
- 版本：1.1.0
- 状态：已发布

## 1. 目标

将 TASDS 仓库自身的结构完整性、脚本语法、生成器行为和示例生成纳入可重复验证。仓库 CI 通过只说明标准工具链自身满足基础检查，不代表任何采用 TASDS 的业务项目通过 G0-G6。

## 2. 本地检查

在仓库根目录执行：

~~~bash
python3 scripts/validate.py
python3 -m unittest discover -s tests -v
python3 scripts/generate.py --config examples/sample-project/project.json --output /tmp/tasds-sample
python3 scripts/validate.py --project-dir /tmp/tasds-sample
~~~

## 3. CI 触发与权限

- 对默认分支的 push 和所有 pull request 运行。
- 使用受支持的 Python 3 版本。
- 最小权限：仅授予读取仓库内容权限。
- 不向校验任务提供生产凭据、部署令牌或外部服务密钥。
- 不在 CI 中部署业务项目或修改仓库内容。

## 4. 必需检查

| 检查 | 目标 | 失败处理 |
|---|---|---|
| 仓库完整性 | 必需规范、Skill、模板、脚本和测试存在且非空 | 阻止合并 |
| Markdown 结构 | 规范与模板具备标题，禁止冲突标记 | 修复文档 |
| Python 语法 | 脚本和测试可解析 | 修复语法错误 |
| 单元测试 | 文档生成器的 profile、覆盖保护和元信息写入 | 修复后重跑 |
| 示例冒烟测试 | 示例配置可生成文档包，manifest 可被校验 | 修复配置或生成器 |

## 5. 项目级验证

采用 TASDS 的软件项目应在自身 CI 中增加项目相关检查，例如 lint、类型检查、单元/集成/E2E 测试、构建、安全扫描、依赖许可证和覆盖率门槛。检查项、版本、命令和阈值必须由项目确认，不由 TASDS 生成器擅自推断。

## 6. 结果报告

报告须区分 PASS、FAIL、BLOCKED 和 NOT RUN。每条结果至少包含命令/检查项、运行环境、结果摘要、证据位置；未运行不得标记通过。自动化门禁不得取代高风险变更所需的人类审批。
