# ASDS-009：Agent 质量度量与运行可观测性规范

**版本：** 1.0  
**适用范围：** 已采用 TASDS Runtime 的 AI Agent 软件交付项目

## 1. 目标

建立可追踪的 Agent 执行事件、模型用量、任务耗时、质量证据、风险和修复计划。可观测性用于工程治理，不将模型自评当作质量事实，也不以单一评分替代人工评审。

## 2. 事件模型

Runtime 将生命周期事件追加到 \`.tasds/runtime/events.jsonl\`。每一行是一个独立 JSON 对象，包含 UUID、UTC 时间戳和事件类型。当前事件包括：

- runtime.initialized：Runtime 配置初始化。
- runtime.prepared：任务清单准备完成。
- task.dry_run：只读派发预览。
- task.started：工作区创建、任务开始。
- task.completed：任务结束并记录提交、门禁与耗时。
- task.failed：执行失败类别。

日志采用追加写入，不覆盖既有事件。事件仅保留分析所需的最小字段，不记录提示词、模型原始输出、环境变量、密钥或个人数据。事件损坏行由质量报告单独计数，不静默修复。

## 3. Agent 用量协议

Adapter Protocol 1.0 可选提供 telemetry：

- provider、model；
- prompt_tokens、completion_tokens、total_tokens；
- cost_usd；
- duration_ms。

数值必须非负且有限；Token 总数在输入/输出均提供时必须等于二者之和。Runtime 拒绝未知字段。未上报的用量记为“未知”，不得按 0 推断。

Token、费用和模型耗时由适配器上报，Runtime 只校验字段和数值结构，不访问模型供应商账单或验证其真实性。汇总时不将事件日志与 TASK 证据重复相加；以最终 TASK 证据为用量统计基准。

## 4. 交付证据成熟度指数

\`scripts/quality.py report --project-dir .\` 生成：

- \`QUALITY-REPORT.md\`：项目概览、TASK 指数、运行统计、风险。
- \`QUALITY-REPAIR-PLAN.md\`：G4/G5 阻塞与建议动作。
- \`.tasds/quality-report.json\`：可供仪表盘读取的机器报告。

单 TASK 指数满分 100，按如下权重计算：

| 维度 | 权重 | 判断 |
|---|---:|---|
| G4 审查与变更控制 | 25 | 既有 G4 审计 PASS |
| G5 测试与验收门禁 | 25 | 既有 G5 审计 PASS |
| 必需测试证据 | 20 | 必需 TEST 通过且具备 URI |
| AC 验收证据 | 15 | 每条 AC 通过且具备 URI |
| 审查证据 | 15 | 审查批准与审查记录有效；无未解决问题 |

项目指数为各 TASK 指数的算术平均值。暂无证据的 TASK 计 0 分，以体现交付证据不完整；未配置必需测试时，测试维度视为 N/A 并给满权重，必须在项目裁剪记录中说明。

**重要：** 该指数衡量“交付证据成熟度”，不衡量代码内在正确性、性能、安全性、可用性、用户满意度或业务效果。不可把 100 分解释为软件没有缺陷。

## 5. 规则风险等级

- CRITICAL：发现 TASK 允许路径越界、禁止路径变更或非法路径。
- HIGH：G4/G5 有阻塞项、执行状态失败/阻塞，或存在审查/测试/验收缺口。
- MEDIUM：尚未派发、执行中或证据不足以判定。
- LOW：G4 与 G5 均 PASS 且无阻塞项。
- UNKNOWN：没有可评估任务。

风险由规则信号生成，不是渗透测试、SAST、依赖漏洞扫描或威胁建模的替代品。高风险必须进入修复流程；CRITICAL 必须阻断合并和发布。

## 6. 修复闭环

修复计划从 G4/G5 阻塞生成建议，不自动修改原 TASK 或代码。责任人必须确认：

1. 阻塞是否准确且与当前 TASK/commit 对应。
2. 修复范围是否仍在 TASK 授权范围；越界变更应拆分或重新授权。
3. 修复后重新运行相关测试和独立 Code Review。
4. 更新真实证据并重跑 G4/G5。
5. 保留修复前后证据和复验结果。

禁止通过删除需求、降低验收标准、改写历史证据或伪造 URI 清除阻塞。

## 7. 数据保留与隐私

事件、用量和质量报告不得包含 API Key、访问令牌、用户秘密、原始对话或不必要个人信息。费用记录以项目汇总为主；访问权限、保留期限和删除规则由项目的数据治理策略约束。

## 8. 命令与验收

~~~bash
python3 scripts/quality.py report --project-dir .
python3 scripts/quality.py report --project-dir . --strict
~~~

Release Gate 至少要求：质量报告可生成；事件格式可解析；用量输入校验；项目/TASK 风险可解释；修复清单能覆盖阻塞项；评分限制已在报告中显式声明。
