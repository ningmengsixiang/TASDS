# TASK 执行证据模板

每个 TASK 完成后，由执行 Agent/CI 写入 \`.tasds/evidence/TASK-###.json\`。不得复制虚构的 SHA、测试状态或链接。

~~~json
{
  "task_id": "TASK-001",
  "branch": "feat/task-001",
  "commit_sha": "真实 Git commit SHA",
  "pull_request_url": "真实 PR URL（如有）",
  "changed_files": ["src/module/feature.py", "tests/module/test_feature.py"],
  "review": {
    "status": "approved",
    "reviewer": "真实审查者",
    "evidence_uri": "PR review URL 或报告路径",
    "findings": []
  },
  "test_runs": [
    {"test_id": "TEST-001", "status": "passed", "evidence_uri": "真实 CI URL/报告路径"}
  ],
  "acceptance": [
    {"criterion_id": "AC-001", "status": "passed", "evidence_uri": "真实验收记录/演示证据"}
  ]
}
~~~

禁止用空链接、猜测 SHA、模型自述或未运行测试冒充证据。超出任务 allowed_paths 会阻塞 G4。
