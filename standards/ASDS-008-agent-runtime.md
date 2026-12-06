# ASDS-008：受控 Agent Runtime 规范

**版本：** 1.0  
**适用范围：** 使用代码 Agent 实施 TASDS TASK 的项目

## 1. 目标与原则

本规范定义从 TASK 执行计划到受控 Agent 调用、独立代码变更及 G4/G5 证据审计的最小运行协议。Runtime 是 Agent 适配层，不是模型本身，也不假设某一 IDE、模型厂商或 Agent 产品已经接入。

必须遵守：默认不执行；逐 TASK 授权；适配器明确配置；任务工作区隔离；真实 Git 数据优先；失败保留现场；G6 发布决策由授权人独立作出。

## 2. 运行生命周期

1. **Init：** 生成 \`.tasds/runtime/runtime.json\`。默认 \`execution.enabled=false\`，不得自动打开。
2. **Prepare：** 校验 TASK 合同和依赖，生成执行 Manifest 与状态文件，不启动 Agent、不运行测试。
3. **Dispatch Dry-run：** 默认只输出待执行 TASK、分支、工作区和确认口令。
4. **Dispatch Execute：** 只有启用执行配置、传入 \`--execute\` 并提供精确口令 \`RUN TASK-001\` 才能启动适配器。
5. **Verify：** Runtime 核对实际 worktree、分支、提交祖先关系、干净状态、Git 文件差异和 TASK 路径范围。
6. **Evidence：** 生成 \`.tasds/evidence/TASK-###.json\`，调用既有 G4/G5 审计，按结果更新状态。

CLI：

~~~bash
python scripts/runtime.py init --project-dir .
python scripts/runtime.py prepare --project-dir .
python scripts/runtime.py dispatch --project-dir . --task-id TASK-001
python scripts/runtime.py dispatch --project-dir . --task-id TASK-001 --execute --confirm "RUN TASK-001"
python scripts/runtime.py status --project-dir .
~~~

## 3. Adapter Protocol 1.0

Runtime 通过标准输入发送一个 JSON 请求，适配器通过标准输出返回一个 JSON 对象。任务合同、REQ、AC、TEST、允许路径和工作区作为输入上下文。适配器负责连接具体 Agent，并负责其内部执行、测试和独立审查工作流。

响应至少包含：

- \`protocol_version\`：固定为 \`1.0\`
- \`task_id\`：与请求一致
- \`status\`：成功响应为 \`succeeded\`
- \`review\`：审查状态、审查者、审查证据 URI、问题清单
- \`test_runs\`：每项必需 TEST 的真实状态与证据 URI
- \`acceptance\`：每项 AC 的验收状态与证据 URI

Runtime 仅把适配器回执作为待审计证据输入，不将 Agent 的自述视作事实。Runtime 从 Git 工作区提取 branch、commit SHA 和 changed_files，并调用 engine.py 做 G4/G5 审计。适配器必须在工作区对应分支上提交代码；不允许 Runtime 帮它自动提交。

## 4. 工作区与依赖治理

- 每个 TASK 使用单独 Git worktree 与独立分支，路径位于主仓库同级的隐藏工作区目录。首次分支为 `tasds/TASK-###`；重试使用 `tasds/TASK-###-retry-N` 和新 worktree，旧现场不自动删除。
- 工作区或分支已存在时拒绝覆盖；不自动清理失败工作区。
- 主工作区存在未提交源代码时阻止派发。
- 每个依赖 TASK 必须先 G4/G5 通过，且其 commit 已集成到配置的 \`base_ref\`。
- Agent 的提交必须是批准基线的后代提交；提交后工作区必须干净。
- Git 文件差异必须完全匹配 TASK 的 \`allowed_paths\`，不得命中 \`forbidden_paths\`。
- 当前实现按序派发。拓扑上同 Wave 可并行不代表共享文件、数据库、环境和 API 冲突已解决。

## 5. 状态与证据

状态至少区分 \`pending\`、\`running\`、\`succeeded\`、\`blocked\` 和 \`failed\`。只有 G4、G5 均 PASS 才能将 TASK 记为 \`succeeded\`。TASK 合同内容变化时，通过 SHA-256 指纹使旧状态失效，并归档旧证据；不得把旧证据用于新合同。

审计失败、适配器异常或路径越界均不自动删除 worktree、分支或日志，须由工程负责人审查后处理。

## 6. 安全要求

1. **默认拒绝执行：** 初始化配置禁用真实执行；启用后仍需每个 TASK 单独确认。
2. **不执行 TASK 命令：** Runtime 不把 \`tests[].command\` 作为 shell 命令执行。由经过授权的适配器或 CI 决定执行方式。
3. **无 Shell 拼接：** 以可执行文件 + 参数数组形式启动，使用 \`shell=false\`；禁止把任务内容拼入命令行。
4. **环境变量最小化：** 子进程只继承显式 allowlist。适配器需使用绝对可执行文件路径。
5. **工作区保护：** 拒绝不安全路径、符号链接根目录、已有工作区和已有分支。
6. **并发与锁：** 同一仓库一次只允许一个 Runtime 操作；锁异常必须人工核查后清除。
7. **最小权限部署：** Git worktree 不是 OS 沙箱。适配器可能继承当前用户权限，生产使用必须考虑容器/虚拟机、凭据隔离、网络出站和资源限制。

## 7. G4/G5/G6 边界

G4/G5 审计根据真实 Git 元数据和适配器提供的审查/测试/验收记录检查结构、范围和状态。现有引擎不验证证据 URI 内容、不证明审查者身份、不亲自重新运行测试。CI 应独立运行测试；语义审查应由不同角色完成。

G4/G5 PASS 不等于上线批准。G6 必须由授权人审查风险、变更、回滚方案和发布窗口后单独批准。Runtime 不自动合并主分支、不创建发布、不执行部署和数据迁移。

## 8. 故障处置

- 适配器超时/异常：记录失败与 stderr 日志，保留 worktree 和分支。
- 无提交、脏工作区、基线不匹配：阻止生成通过证据。
- 路径越界：记录失败，交给负责人审查；不得自动删改越界文件。
- TASK 合同变更：重新 Prepare；旧证据归档，相关工作区须人工判断是否重做。
- 锁文件遗留：确认不存在运行进程后再人工删除。

## 9. 质量观测扩展

ASDS-009 进一步规定 Runtime 事件、Token/成本遥测、交付证据成熟度指数、风险等级及修复计划。Runtime 的执行安全要求仍以本规范为准，质量评分不得反向降低执行权限。

## 10. 最小验收

发布 Runtime 前必须通过：配置默认禁用、Dry-run 不创建 worktree、执行授权口令验证、环境变量 allowlist、Adapter 协议校验、分支/基线校验、提交差异范围审计、G4/G5 自动门禁、TASK 变更导致证据失效和 CI 回归。
