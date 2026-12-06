#!/usr/bin/env python3
"""Validate TASDS repository structure and generated project documentation packs."""
from __future__ import annotations
import argparse, ast, json, re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
REQUIRED = [
    "README.md", "docs/architecture/multi-agent-collaboration-engine.md", "docs/operations/factory-quickstart-1.9.md", "docs/operations/distributed-execution-2.0.md",
    "standards/ASDS-001.md", "standards/ASDS-002-document-catalog.md",
    "standards/ASDS-003-agent-execution.md", "standards/ASDS-004-document-generation.md",
    "standards/ASDS-005-validation-ci.md", "standards/ASDS-006-document-orchestration.md",
    "standards/ASDS-007-agent-execution.md", "standards/ASDS-008-agent-runtime.md", "standards/ASDS-009-quality-observability.md", "standards/ASDS-010-control-center.md", "standards/ASDS-011-factory-orchestration.md", "standards/ASDS-012-factory-agent-dispatch.md", "standards/ASDS-013-multi-agent-collaboration.md", "standards/ASDS-014-distributed-execution.md",
    "skills/tasds/SKILL.md", "skills/tasds/agent-roles.json",
    "scripts/generate.py", "scripts/orchestrate.py", "scripts/engine.py", "scripts/runtime.py", "scripts/quality.py", "scripts/control_center.py", "scripts/factory.py", "scripts/collaboration.py", "scripts/worker_queue.py", "scripts/validate.py",
    "tests/test_generator.py", "tests/test_orchestrate.py", "tests/test_engine.py", "tests/test_runtime.py", "tests/test_quality.py", "tests/test_control_center.py", "tests/test_factory.py", "tests/test_collaboration.py", "tests/test_worker_queue.py",
    "schemas/task.schema.json", "schemas/evidence.schema.json", "schemas/runtime-config.schema.json", "schemas/adapter-response.schema.json", "schemas/runtime-event.schema.json", "schemas/quality-report.schema.json", "schemas/control-center-snapshot.schema.json", "schemas/factory-config.schema.json", "schemas/factory-assignment-plan.schema.json", "schemas/factory-agent-profile.schema.json", "schemas/factory-dispatch.schema.json", "schemas/collaboration.schema.json", "schemas/collaboration-board.schema.json", "schemas/worker-queue-event.schema.json", "schemas/collaboration-event.schema.json", "schemas/worker-queue-event.schema.json",
    "templates/PROJECT-CONTEXT.md", "templates/PRD.md", "templates/TASK.md",
    "templates/TEST-PLAN.md", "templates/TRACEABILITY-MATRIX.md", "templates/ADR.md",
    "templates/architecture/functional-architecture.md",
    "templates/architecture/technical-architecture.md", "templates/ux/ui-ux-spec.md",
    "templates/data/data-model.md", "templates/api/api-contract.md",
    "templates/quality/security-nfr.md", "templates/engineering/code-review-release.md",
    "templates/engineering/task-contract.md", "templates/engineering/execution-evidence.md",
    "templates/engineering/agent-adapter-contract.md", "templates/engineering/collaboration-runbook.md", "templates/engineering/runtime-config.example.json",
    "templates/acceptance/acceptance-matrix.md", ".github/workflows/quality.yml",
    "examples/factory-workspace/README.md", "examples/factory-workspace/agent-backend.example.json", "examples/factory-workspace/agent-qa.example.json", "examples/factory-workspace/agent-security.example.json", "examples/factory-workspace/team-platform.example.json",
    "examples/sample-project/project.json",
    "examples/sample-project/traceability-demo/PRD.md",
    "examples/sample-project/traceability-demo/architecture/functional-architecture.md",
    "examples/sample-project/traceability-demo/tasks/TASK-001.md",
    "examples/sample-project/traceability-demo/tests/TEST-001.md",
    "examples/sample-project/traceability-demo/acceptance/acceptance-matrix.md",
    "examples/sample-project/traceability-demo/.tasds/tasks/TASK-001.json",
    "examples/sample-project/traceability-demo/.tasds/tasks/TASK-002.json",
]
SKILL_MODES = ("项目初始化", "已有项目规范化", "文档编排", "功能开发准备", "自主开发", "验收交付")


def validate_repository():
    errors = []
    for rel in REQUIRED:
        path = ROOT / rel
        if not path.is_file():
            errors.append(f"缺少必需文件：{rel}")
            continue
        try:
            body = path.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError) as exc:
            errors.append(f"文件无法按 UTF-8 读取：{rel} ({exc})")
            continue
        if not body.strip():
            errors.append(f"必需文件为空：{rel}")
        if rel.endswith(".md") and not re.search(r"(?m)^# ", body):
            errors.append(f"Markdown 文件必须包含 H1 标题：{rel}")

    skill_path = ROOT / "skills/tasds/SKILL.md"
    if skill_path.exists():
        skill = skill_path.read_text(encoding="utf-8")
        for mode in SKILL_MODES:
            if mode not in skill:
                errors.append(f"Skill 缺少工作模式：{mode}")
        for entry in ("scripts/generate.py", "scripts/orchestrate.py", "scripts/engine.py", "scripts/runtime.py", "scripts/quality.py", "scripts/control_center.py", "scripts/factory.py", "scripts/collaboration.py", "scripts/worker_queue.py"):
            if entry not in skill:
                errors.append(f"Skill 未说明工具：{entry}")

    python_files = ("scripts/generate.py", "scripts/orchestrate.py", "scripts/engine.py", "scripts/runtime.py", "scripts/quality.py", "scripts/control_center.py", "scripts/factory.py",
                    "scripts/validate.py", "tests/test_generator.py", "tests/test_orchestrate.py",
                    "tests/test_engine.py", "tests/test_runtime.py", "tests/test_quality.py", "tests/test_control_center.py", "tests/test_factory.py", "tests/test_collaboration.py", "tests/test_worker_queue.py")
    for rel in python_files:
        path = ROOT / rel
        if path.exists():
            try:
                ast.parse(path.read_text(encoding="utf-8"), filename=rel)
            except SyntaxError as exc:
                errors.append(f"Python 语法错误：{rel}:{exc.lineno} {exc.msg}")

    for rel in ("skills/tasds/agent-roles.json", "schemas/task.schema.json", "schemas/evidence.schema.json",
                "schemas/runtime-config.schema.json", "schemas/adapter-response.schema.json",
                "schemas/runtime-event.schema.json", "schemas/quality-report.schema.json", "schemas/control-center-snapshot.schema.json", "schemas/factory-config.schema.json", "schemas/factory-assignment-plan.schema.json", "schemas/factory-agent-profile.schema.json", "schemas/factory-dispatch.schema.json", "schemas/collaboration.schema.json", "schemas/collaboration-board.schema.json",
                "templates/engineering/runtime-config.example.json", "examples/factory-workspace/agent-backend.example.json", "examples/factory-workspace/agent-qa.example.json", "examples/factory-workspace/agent-security.example.json", "examples/factory-workspace/team-platform.example.json",
                "examples/sample-project/project.json",
                "examples/sample-project/traceability-demo/.tasds/tasks/TASK-001.json",
                "examples/sample-project/traceability-demo/.tasds/tasks/TASK-002.json"):
        path = ROOT / rel
        if path.exists():
            try:
                json.loads(path.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError) as exc:
                errors.append(f"JSON 文件无效：{rel}: {exc}")

    for folder in (ROOT / "standards", ROOT / "templates", ROOT / "skills"):
        if folder.exists():
            for path in folder.rglob("*.md"):
                body = path.read_text(encoding="utf-8")
                if re.search(r"(?m)^<<<<<<< |^=======\\s*$|^>>>>>>> ", body):
                    errors.append(f"发现 Git 冲突标记：{path.relative_to(ROOT)}")
    return errors


def validate_project(project_dir):
    errors = []
    project_dir = project_dir.expanduser().resolve()
    manifest_path = project_dir / ".tasds-manifest.json"
    if not manifest_path.is_file():
        return [f"找不到文档包 manifest：{manifest_path}"]
    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        return [f"manifest 无法读取：{exc}"]
    if not isinstance(manifest, dict):
        return ["manifest 顶层必须为 JSON object"]
    project = manifest.get("project")
    if not isinstance(project, dict):
        return ["manifest 缺少 project object"]
    for key in ("project_name", "project_slug", "version"):
        if not isinstance(project.get(key), str) or not project[key].strip():
            errors.append(f"manifest 缺少有效项目字段：{key}")
    files = manifest.get("files")
    if not isinstance(files, list) or not files or not all(isinstance(x, str) for x in files):
        errors.append("manifest 的 files 必须为非空字符串数组")
        return errors
    if len(files) != len(set(files)):
        errors.append("manifest 的 files 不应包含重复路径")
    for rel in files:
        target = (project_dir / rel).resolve()
        if project_dir not in target.parents and target != project_dir:
            errors.append(f"manifest 中存在越界路径：{rel}")
        elif not target.is_file():
            errors.append(f"生成文件不存在：{rel}")
        elif target.stat().st_size == 0:
            errors.append(f"生成文件为空：{rel}")
    if "DOCUMENT-INDEX.md" not in files:
        errors.append("manifest 未登记 DOCUMENT-INDEX.md")
    return errors


def main():
    parser = argparse.ArgumentParser(description="Validate TASDS repository or generated docs.")
    parser.add_argument("--project-dir", type=Path)
    args = parser.parse_args()
    errors = validate_project(args.project_dir) if args.project_dir else validate_repository()
    if errors:
        print("TASDS validation: FAIL")
        for error in errors:
            print(f"- {error}")
        return 1
    label = f"project pack: {args.project_dir}" if args.project_dir else f"repository ({len(REQUIRED)} required files)"
    print(f"TASDS validation: PASS — {label}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
