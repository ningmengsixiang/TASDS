# TASK-### — 可执行任务契约

将此任务转为 \`.tasds/tasks/TASK-###.json\`，供 TASDS 执行引擎读取。下方是合法 JSON 结构示例：

~~~json
{
  "task_id": "TASK-001",
  "title": "实现明确的交付目标",
  "requirement_ids": ["REQ-001"],
  "owner_role": "backend",
  "depends_on": [],
  "allowed_paths": ["src/module/**", "tests/module/**"],
  "forbidden_paths": ["src/module/secrets/**"],
  "acceptance_criteria": ["AC-001"],
  "tests": [
    {"test_id": "TEST-001", "command": "pytest tests/module/test_feature.py", "required": true}
  ]
}
~~~

## 规则

- 一个 TASK 对应一个可审查、可测试、可回滚的交付目标。
- requirement_ids 指向已批准 REQ；acceptance_criteria 指向 PRD 中的 AC。
- owner_role 从 skills/tasds/agent-roles.json 角色目录中选择。
- depends_on 只表达真实先后依赖；无依赖使用空数组。
- allowed_paths 必须具体；forbidden_paths 优先于 allowed_paths。
- tests 声明必需验证命令。引擎只读取命令文本，不会执行它们；真实运行由 Agent/CI 在隔离环境完成。
- 生产部署、数据迁移和权限扩张不得默认为普通代码任务。

状态：DRAFT → READY → IN_PROGRESS → REVIEW → VERIFY → DONE；任一阶段可为 BLOCKED。只有真实证据通过 G4/G5 审查后才标记 DONE。
