# ASDS-007：Agent 任务执行、协作与工程证据

- 文档编号：ASDS-007
- 版本：1.3.0
- 状态：已发布

## 1. 目的

建立从已批准需求和设计到 Agent 代码变更、测试、审查及验收的执行控制层，定义任务契约、角色分工、依赖编排、文件权限边界和证据要求。

## 2. 双层运行模式

- **Agent 运行层**：理解任务、阅读代码、修改代码、编写测试、运行项目验证并提交证据。具体模型/Agent/IDE 由用户执行环境提供。
- **TASDS 控制层**：校验任务契约、检查依赖关系、输出执行顺序、审核变更范围声明、检查审查/测试/验收证据结构并输出 G4/G5 状态。

TASDS CLI 不假设可调用某个模型，也不执行 TASK 中的 shell 命令；它提供跨 Agent 运行环境可复用的合同和审计接口。

## 3. 角色协作

角色目录见 \`skills/tasds/agent-roles.json\`：architect、backend、frontend、fullstack、data、qa、security、devops、mobile、docs。运行环境可映射为独立 Agent，也可由同一个 Agent 以不同专家提示顺序执行。

每个 TASK 指定一个主要 owner_role；协作角色及交付接口必须明确。代码实现者不应自行批准高风险变更；审查和测试尽可能独立复核。Agent 间交接以任务契约、文件变更、接口契约和证据为准。

## 4. 机器可读 TASK 契约

项目目录约定：

\`\`\`
.tasds/
  tasks/
    TASK-001.json
    TASK-002.json
  evidence/
    TASK-001.json
\`\`\`

TASK 至少包含 task_id、title、requirement_ids、owner_role、depends_on、allowed_paths、forbidden_paths、acceptance_criteria、tests。结构参考 \`schemas/task.schema.json\`。

## 5. 依赖编排

\`\`\`bash
python3 scripts/engine.py plan --project-dir .
\`\`\`

引擎生成拓扑执行顺序和并行 Wave：
- 同一 Wave 无显式依赖，可评估并行；
- 并行前仍须检查文件范围重叠、数据库/API/共享资源冲突；
- 依赖任务失败或阻塞，下游任务不得启动；
- 同一文件不可由多个 Agent 同时修改，除非有明确协调方案。

输出 \`EXECUTION-PLAN.md\` 和 \`.tasds/execution-plan.json\`。

## 6. 文件范围与最小权限

每项任务必须声明具体 allowed_paths；forbidden_paths 优先级更高。Agent 执行前检查分支、工作区和已有未提交改动；完成后报告 changed_files。所有变更文件必须匹配允许范围。超范围时暂停，拆分任务或先更新契约并获批准。数据迁移、生产数据、权限扩张、强推、删除、部署和费用操作仍须单独显式授权。

## 7. 执行证据与 G4/G5

每项 TASK 完成后写入 \`.tasds/evidence/TASK-###.json\`。结构参考 \`schemas/evidence.schema.json\` 和 \`templates/engineering/execution-evidence.md\`。

最低证据：真实 branch、commit_sha、changed_files；review（批准状态、审查者、证据、未解决问题）；每项必需 TEST 的运行状态和证据；每条 AC 的验收结果和证据。

\`\`\`bash
python3 scripts/engine.py audit --project-dir .
python3 scripts/engine.py audit --project-dir . --gate G4
python3 scripts/engine.py audit --project-dir . --gate G5
\`\`\`

- G4：提交记录和变更范围符合契约，代码审查已批准，无未解决审查问题。
- G5：所有必需测试通过且有证据，每条验收标准通过且有证据。
- 缺失、失败或未运行的证据阻塞对应门禁。

审计只检查结构和声明的变更范围，不会拉取远端 diff、重新执行测试、验证 URL 内容或证明审查者身份。G4/G5 PASS 不替代独立审查、CI 状态核验或 G6 发布批准。

## 8. G6 发布授权

生产发布、数据迁移或外部费用操作必须逐次获得授权人批准，并留存发布计划、影响评估、回滚和监控证据。

## 9. Agent 执行协议

1. 领取任务前读取 REQ、设计、ADR、API/数据契约和依赖任务结果。
2. 确认 owner_role、allowed_paths、forbidden_paths、AC 和必需 TEST。
3. 检查工作区、分支、用户未提交改动；不可覆盖他人工作。
4. 先写/更新测试，再实施最小变更。
5. 运行验证命令；保留原始 CI/测试证据，未运行标记 not_run。
6. 提交变更并生成证据，不得伪造 SHA、PR、测试或验收记录。
7. 由审查者审查；修复意见后重跑受影响测试。
8. 审计通过且语义评审完成后，任务才可进入 DONE。

## 10. 安全与真实性

引擎不会执行从需求、文档或 TASK 获取的 shell 命令。执行动作由具备权限隔离、沙箱和用户授权的 Agent 运行环境处理。秘密和个人数据不得写入证据文件或 CI 日志。
