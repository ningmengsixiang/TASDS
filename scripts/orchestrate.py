#!/usr/bin/env python3
"""Audit requirement traceability and TASDS G1-G3 readiness without third-party deps."""
from __future__ import annotations

import argparse
import json
import re
import sys
from collections import Counter
from pathlib import Path
from typing import Any

REQ_RE = re.compile(r"\bREQ-\d{3,}\b")
REQ_HEADING_RE = re.compile(r"(?m)^#{2,6}\s+(REQ-\d{3,})\b.*$")
AC_RE = re.compile(r"(验收标准|验收条件|Acceptance Criteria|\bAC-\d{3,}\b)", re.IGNORECASE)
EXCLUDED_DIRS = {".git", ".github", "node_modules", "vendor", "__pycache__"}


def markdown_files(project_dir: Path) -> list[Path]:
    return [
        path for path in project_dir.rglob("*.md")
        if not any(part in EXCLUDED_DIRS for part in path.relative_to(project_dir).parts)
        and "TRACEABILITY-AUDIT" not in path.name.upper()
    ]


def classify(path: Path, root: Path) -> str:
    rel = path.relative_to(root)
    parts = [part.lower() for part in rel.parts]
    name = path.name.lower()
    if name == "prd.md" or name.startswith("prd-"):
        return "requirements"
    if "acceptance" in parts or "验收" in name or "acceptance" in name:
        return "acceptance"
    if "tests" in parts or "test" in parts or name.startswith("test") or name == "test-plan.md":
        return "tests"
    if "tasks" in parts or "task" in parts or name.startswith("task"):
        return "tasks"
    if any(part in parts for part in ("architecture", "ux", "data", "api", "quality", "design", "sdd")):
        return "design"
    if name.startswith("adr") or name == "adr.md":
        return "design"
    return "other"


def _read(paths: list[Path]) -> dict[Path, str]:
    content: dict[Path, str] = {}
    for path in paths:
        try:
            content[path] = path.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError):
            content[path] = ""
    return content


def _ids(contents: dict[Path, str]) -> set[str]:
    return {req_id for text in contents.values() for req_id in REQ_RE.findall(text)}


def audit_project(project_dir: Path) -> dict[str, Any]:
    root = project_dir.expanduser().resolve()
    if not root.is_dir():
        raise ValueError(f"项目文档目录不存在：{root}")

    files = markdown_files(root)
    categories: dict[str, list[Path]] = {
        key: [path for path in files if classify(path, root) == key]
        for key in ("requirements", "design", "tasks", "tests", "acceptance")
    }
    content = _read(files)
    prd_contents = {p: content[p] for p in categories["requirements"]}
    prd = "\n".join(prd_contents.values())

    requirement_headers = REQ_HEADING_RE.findall(prd)
    requirement_ids = sorted(set(requirement_headers or REQ_RE.findall(prd)))
    duplicate_headers = sorted(
        req_id for req_id, count in Counter(requirement_headers).items() if count > 1
    )

    requirement_blocks: dict[str, str] = {}
    matches = list(REQ_HEADING_RE.finditer(prd))
    for index, match in enumerate(matches):
        end = matches[index + 1].start() if index + 1 < len(matches) else len(prd)
        requirement_blocks[match.group(1)] = prd[match.end():end]

    design_ids = _ids({p: content[p] for p in categories["design"]})
    task_ids = _ids({p: content[p] for p in categories["tasks"]})
    test_ids = _ids({p: content[p] for p in categories["tests"]})
    acceptance_ids = _ids({p: content[p] for p in categories["acceptance"]})

    details = []
    for req_id in requirement_ids:
        block = requirement_blocks.get(req_id, "")
        details.append({
            "requirement_id": req_id,
            "has_acceptance_criteria": bool(AC_RE.search(block)),
            "design": req_id in design_ids,
            "task": req_id in task_ids,
            "test": req_id in test_ids,
            "acceptance": req_id in acceptance_ids,
        })

    missing_ac = [item["requirement_id"] for item in details if not item["has_acceptance_criteria"]]
    missing_design = [item["requirement_id"] for item in details if not item["design"]]
    missing_task = [item["requirement_id"] for item in details if not item["task"]]
    missing_test = [item["requirement_id"] for item in details if not item["test"]]
    missing_acceptance = [item["requirement_id"] for item in details if not item["acceptance"]]

    g1_blockers = []
    if not categories["requirements"]:
        g1_blockers.append("未找到 PRD.md / PRD-*.md")
    if not requirement_ids:
        g1_blockers.append("PRD 中未发现 REQ-001 格式的正式需求 ID")
    if duplicate_headers:
        g1_blockers.append("PRD 存在重复需求定义：" + ", ".join(duplicate_headers))
    if missing_ac:
        g1_blockers.append("以下需求缺少可识别的验收标准：" + ", ".join(missing_ac))

    g2_blockers = []
    if not categories["design"]:
        g2_blockers.append("未发现架构、UX、数据、API、安全或 ADR 设计文档")
    if missing_design:
        g2_blockers.append("以下需求未关联任何设计文档：" + ", ".join(missing_design))

    g3_blockers = []
    for label, paths, missing in (
        ("任务", categories["tasks"], missing_task),
        ("测试", categories["tests"], missing_test),
        ("验收", categories["acceptance"], missing_acceptance),
    ):
        if not paths:
            g3_blockers.append(f"未发现{label}文档")
        if missing:
            g3_blockers.append(f"以下需求未关联{label}：" + ", ".join(missing))

    gates = {
        "G1": {"status": "PASS" if not g1_blockers else "BLOCKED", "blockers": g1_blockers},
        "G2": {"status": "PASS" if not g2_blockers and not g1_blockers else "BLOCKED", "blockers": g2_blockers},
        "G3": {"status": "PASS" if not g3_blockers and not g2_blockers and not g1_blockers else "BLOCKED", "blockers": g3_blockers},
    }
    total = len(requirement_ids)

    def coverage(key: str) -> dict[str, int | float]:
        covered = sum(1 for item in details if item[key])
        return {"covered": covered, "total": total, "ratio": round(covered / total, 4) if total else 0.0}

    return {
        "project_dir": str(root),
        "requirements": requirement_ids,
        "duplicate_requirement_definitions": duplicate_headers,
        "coverage": {
            "acceptance_criteria": {
                "covered": total - len(missing_ac), "total": total,
                "ratio": round((total - len(missing_ac)) / total, 4) if total else 0.0,
            },
            "design": coverage("design"),
            "tasks": coverage("task"),
            "tests": coverage("test"),
            "acceptance": coverage("acceptance"),
        },
        "missing": {
            "acceptance_criteria": missing_ac,
            "design": missing_design,
            "tasks": missing_task,
            "tests": missing_test,
            "acceptance": missing_acceptance,
        },
        "requirement_details": details,
        "documents": {
            key: [str(path.relative_to(root)) for path in paths]
            for key, paths in categories.items()
        },
        "gates": gates,
        "limitations": [
            "此审计只验证 Markdown 文档中的结构化 ID 引用，不证明需求内容在业务语义上正确。",
            "此审计不读取代码仓库历史、PR、CI 结果或真实测试日志，不得据此宣称 G4-G6 通过。",
            "Agent/负责人仍须进行语义评审、代码审查、测试证据核验和发布审批。",
        ],
    }


def render_markdown(report: dict[str, Any]) -> str:
    lines = [
        "# TASDS 需求追踪审计报告",
        "",
        f"- 项目目录：{report['project_dir']}",
        f"- 需求数量：{len(report['requirements'])}",
        "",
        "## 阶段门禁",
        "",
        "| 门禁 | 状态 | 阻塞项 |",
        "|---|---|---|",
    ]
    for gate, result in report["gates"].items():
        blockers = "；".join(result["blockers"]) or "无"
        lines.append(f"| {gate} | **{result['status']}** | {blockers} |")
    lines += [
        "",
        "## 需求覆盖率",
        "",
        "| 维度 | 覆盖 | 总数 | 比例 |",
        "|---|---:|---:|---:|",
    ]
    labels = {
        "acceptance_criteria": "验收标准",
        "design": "设计引用",
        "tasks": "任务引用",
        "tests": "测试引用",
        "acceptance": "验收引用",
    }
    for key, value in report["coverage"].items():
        lines.append(f"| {labels[key]} | {value['covered']} | {value['total']} | {value['ratio']:.0%} |")
    lines += ["", "## 逐需求检查", "", "| REQ | 验收标准 | 设计 | 任务 | 测试 | 验收 |", "|---|---|---|---|---|---|"]
    for item in report["requirement_details"]:
        cells = ["是" if item[key] else "缺失" for key in ("has_acceptance_criteria", "design", "task", "test", "acceptance")]
        lines.append("| " + item["requirement_id"] + " | " + " | ".join(cells) + " |")
    lines += ["", "## 审计边界", ""]
    lines.extend(f"- {limitation}" for limitation in report["limitations"])
    lines.append("")
    return "\n".join(lines)


def main() -> int:
    parser = argparse.ArgumentParser(description="TASDS document orchestration and traceability audit.")
    sub = parser.add_subparsers(dest="command", required=True)
    audit = sub.add_parser("audit", help="审计需求到设计、任务、测试和验收的追踪链")
    audit.add_argument("--project-dir", type=Path, required=True, help="项目文档根目录")
    audit.add_argument("--gate", choices=("G1", "G2", "G3"), help="要求指定门禁通过，否则返回非零")
    audit.add_argument("--report", type=Path, help="Markdown 报告路径，默认写入项目目录")
    audit.add_argument("--json", type=Path, help="机器可读 JSON 报告路径，默认写入项目目录")
    args = parser.parse_args()

    try:
        report = audit_project(args.project_dir)
    except ValueError as exc:
        print(f"TASDS audit: ERROR — {exc}", file=sys.stderr)
        return 2

    report_path = args.report or (args.project_dir.expanduser().resolve() / "TRACEABILITY-AUDIT.md")
    json_path = args.json or (args.project_dir.expanduser().resolve() / ".tasds-audit.json")
    report_path.write_text(render_markdown(report), encoding="utf-8")
    json_path.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    print(f"TASDS audit: {args.gate + ' ' + report['gates'][args.gate]['status'] if args.gate else 'completed'}")
    print(f"Requirements: {len(report['requirements'])}")
    for key, value in report["coverage"].items():
        print(f"{key}: {value['covered']}/{value['total']} ({value['ratio']:.0%})")
    print(f"Markdown report: {report_path}")
    print(f"JSON report: {json_path}")

    if args.gate and report["gates"][args.gate]["status"] != "PASS":
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
