#!/usr/bin/env python3
"""Validate TASDS repository structure and generated project documentation packs."""
from __future__ import annotations
import argparse, ast, json, re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
REQUIRED = [
    "README.md", "standards/ASDS-001.md", "standards/ASDS-002-document-catalog.md",
    "standards/ASDS-003-agent-execution.md", "standards/ASDS-004-document-generation.md",
    "standards/ASDS-005-validation-ci.md", "standards/ASDS-006-document-orchestration.md",
    "skills/tasds/SKILL.md", "scripts/generate.py", "scripts/orchestrate.py",
    "scripts/validate.py", "tests/test_generator.py", "tests/test_orchestrate.py",
    "templates/PROJECT-CONTEXT.md", "templates/PRD.md", "templates/TASK.md",
    "templates/TEST-PLAN.md", "templates/TRACEABILITY-MATRIX.md", "templates/ADR.md",
    "templates/architecture/functional-architecture.md",
    "templates/architecture/technical-architecture.md", "templates/ux/ui-ux-spec.md",
    "templates/data/data-model.md", "templates/api/api-contract.md",
    "templates/quality/security-nfr.md", "templates/engineering/code-review-release.md",
    "templates/acceptance/acceptance-matrix.md", ".github/workflows/quality.yml",
    "examples/sample-project/project.json",
    "examples/sample-project/traceability-demo/PRD.md",
    "examples/sample-project/traceability-demo/architecture/functional-architecture.md",
    "examples/sample-project/traceability-demo/tasks/TASK-001.md",
    "examples/sample-project/traceability-demo/tests/TEST-001.md",
    "examples/sample-project/traceability-demo/acceptance/acceptance-matrix.md",
]
REQUIRED_SKILL_MODES = ("项目初始化", "已有项目规范化", "文档编排", "功能开发准备", "自主开发", "验收交付")


def validate_repository() -> list[str]:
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
        for mode in REQUIRED_SKILL_MODES:
            if mode not in skill:
                errors.append(f"Skill 缺少工作模式：{mode}")
        if "scripts/generate.py" not in skill or "scripts/orchestrate.py" not in skill:
            errors.append("Skill 未说明文档生成器和追踪审计器的使用方式")

    for rel in ("scripts/generate.py", "scripts/orchestrate.py", "scripts/validate.py",
                "tests/test_generator.py", "tests/test_orchestrate.py"):
        path = ROOT / rel
        if path.exists():
            try:
                ast.parse(path.read_text(encoding="utf-8"), filename=rel)
            except SyntaxError as exc:
                errors.append(f"Python 语法错误：{rel}:{exc.lineno} {exc.msg}")

    for folder in (ROOT / "standards", ROOT / "templates", ROOT / "skills"):
        if folder.exists():
            for path in folder.rglob("*.md"):
                body = path.read_text(encoding="utf-8")
                if re.search(r"(?m)^<<<<<<< |^=======\s*$|^>>>>>>> ", body):
                    errors.append(f"发现 Git 冲突标记：{path.relative_to(ROOT)}")
    return errors


def validate_project(project_dir: Path) -> list[str]:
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
    if not isinstance(files, list) or not files:
        errors.append("manifest 的 files 必须为非空数组")
        return errors
    if not all(isinstance(rel, str) for rel in files):
        errors.append("manifest 的 files 必须全部为字符串路径")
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


def main() -> int:
    parser = argparse.ArgumentParser(description="Validate TASDS repository or generated docs.")
    parser.add_argument("--project-dir", type=Path, help="校验已生成的 TASDS 项目文档目录")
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
