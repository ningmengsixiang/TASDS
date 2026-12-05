# TASDS 1.3.0 任务执行演示

本示例包含 REQ→设计→TASK→TEST→验收追踪材料，以及机器可读 TASK 契约。代码目录和执行证据尚未提供，因此此示例只演示计划生成；G4/G5 应保持 BLOCKED，不代表任务已经执行。

从仓库根目录运行：

~~~bash
python3 scripts/engine.py plan --project-dir examples/sample-project/traceability-demo
python3 scripts/engine.py audit --project-dir examples/sample-project/traceability-demo
~~~

预期执行计划：Wave 0 为 TASK-001；Wave 1 为 TASK-002。要使 G4/G5 通过，必须在真实项目代码执行后，为每个 TASK 写入真实的 .tasds/evidence/TASK-###.json。
