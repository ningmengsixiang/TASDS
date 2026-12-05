#!/usr/bin/env python3
"""TASDS delivery evidence, runtime telemetry, risk and repair reporting."""
from __future__ import annotations

import argparse
import json
import math
import re
import sys
from collections import Counter
from pathlib import Path

from engine import audit_evidence, load_tasks

VERSION = "1.0"
RISK_ORDER = {"LOW": 0, "MEDIUM": 1, "HIGH": 2, "CRITICAL": 3}


def read_json(path, default=None):
    if not path.is_file():
        return default
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ValueError(f"Cannot read {path}: {exc}") from exc


def load_events(path):
    events, malformed = [], []
    if not path.is_file():
        return events, malformed
    for line_no, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        if not line.strip():
            continue
        try:
            item = json.loads(line)
            if not isinstance(item, dict) or not isinstance(item.get("event_type"), str):
                raise ValueError("event_type missing")
            events.append(item)
        except (json.JSONDecodeError, ValueError):
            malformed.append(line_no)
    return events, malformed


def score_task(task, evidence, audit_row):
    """Evidence maturity score, not a static/code correctness score."""
    if not isinstance(evidence, dict):
        evidence = {}
    components = {}
    components["G4_review_and_change_control"] = 25 if audit_row["G4"]["status"] == "PASS" else 0
    components["G5_test_and_acceptance_gate"] = 25 if audit_row["G5"]["status"] == "PASS" else 0

    required_tests = [spec for spec in task.get("tests", []) if spec.get("required", True)]
    test_runs = evidence.get("test_runs", [])
    if not isinstance(test_runs, list):
        test_runs = []
    test_map = {
        item.get("test_id"): item for item in test_runs
        if isinstance(item, dict)
    }
    if required_tests:
        test_ratio = sum(
            1 for spec in required_tests
            if test_map.get(spec["test_id"], {}).get("status") == "passed"
            and test_map.get(spec["test_id"], {}).get("evidence_uri")
        ) / len(required_tests)
        components["required_test_evidence"] = round(20 * test_ratio, 2)
    else:
        test_ratio = None
        components["required_test_evidence"] = 20

    acceptance = evidence.get("acceptance", [])
    if not isinstance(acceptance, list):
        acceptance = []
    ac_records = {
        item.get("criterion_id"): item for item in acceptance
        if isinstance(item, dict)
    }
    criteria = task.get("acceptance_criteria", [])
    ac_ratio = sum(
        1 for criterion in criteria
        if ac_records.get(criterion, {}).get("status") == "passed"
        and ac_records.get(criterion, {}).get("evidence_uri")
    ) / len(criteria) if criteria else 0
    components["acceptance_evidence"] = round(15 * ac_ratio, 2)

    review = evidence.get("review", {})
    if not isinstance(review, dict):
        review = {}
    review_score = 0
    if review.get("status") == "approved" and review.get("reviewer") and review.get("evidence_uri"):
        review_score += 10
    findings = review.get("findings", [])
    unresolved = [
        item for item in findings
        if isinstance(item, dict) and item.get("status") in ("open", "unresolved")
    ] if isinstance(findings, list) else []
    if review_score and not unresolved:
        review_score += 5
    components["review_evidence"] = review_score
    total = round(sum(components.values()), 2)
    return {
        "score": total,
        "components": components,
        "required_test_pass_rate": round(test_ratio, 4) if test_ratio is not None else None,
        "acceptance_pass_rate": round(ac_ratio, 4),
        "unresolved_findings": len(unresolved),
        "score_label": "evidence_maturity_not_code_quality",
    }


def metric_number(value, integer=False):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    if not math.isfinite(value) or value < 0 or (integer and not isinstance(value, int)):
        return None
    return value


def risk_for(audit_row, state_item):
    blockers = audit_row["G4"]["blockers"] + audit_row["G5"]["blockers"]
    scope_patterns = ("超出 allowed_paths", "命中禁止修改路径", "非法或不安全的 changed_file",
                      "Changed files violate TASK", "Changed file", "path scope")
    if any(any(pattern in blocker for pattern in scope_patterns) for blocker in blockers):
        return "CRITICAL"
    if state_item.get("status") == "failed":
        return "HIGH"
    if blockers or state_item.get("status") in ("running", "blocked"):
        return "HIGH"
    if not blockers and audit_row["G4"]["status"] == "PASS" and audit_row["G5"]["status"] == "PASS":
        return "LOW"
    return "MEDIUM"


def repair_for(blocker):
    lowered = blocker.lower()
    if "allowed_paths" in blocker or "禁止修改路径" in blocker or "path scope" in lowered or "changed_file" in lowered:
        return ("CRITICAL", "暂停合并与发布；由负责人逐项检查 Git diff，拆分越界变更或修订 TASK 合同并重新授权。")
    if "代码审查尚未批准" in blocker or "review" in lowered:
        return ("HIGH", "安排与实施 Agent 不同的审查者完成独立审查；记录审查者、问题清单和可核验审查证据。")
    test_id = re.search(r"(TEST-\d{3,})", blocker)
    if test_id:
        return ("HIGH", f"在受控 CI 环境重新运行 {test_id.group(1)}；失败先修复，再保存真实日志与测试报告链接。")
    ac_id = re.search(r"(AC-\d{3,})", blocker)
    if ac_id:
        return ("HIGH", f"补齐 {ac_id.group(1)} 的可观察验收步骤、结果和证据；不得用文字声明替代验证。")
    if "commit_sha" in blocker or "commit" in lowered:
        return ("HIGH", "核对实际 Git commit、分支和基线关系，回填真实提交 SHA 后重新审计。")
    if "changed_files" in blocker or "变更文件" in blocker:
        return ("HIGH", "从 Git diff 获取实际变更文件清单，确认非空且全部在 TASK 允许范围内。")
    if "证据" in blocker or "evidence" in lowered:
        return ("HIGH", "补充真实执行产物、日志或审查记录 URI；检查证据与 TASK/commit 对应，不得伪造。")
    if "dependency" in lowered or "依赖" in blocker:
        return ("HIGH", "先完成上游 TASK 的 G4/G5 审计，并将其 commit 集成到当前基线，再执行下游任务。")
    return ("MEDIUM", "查看工程审计报告与原始 TASK 合同，明确缺失项负责人，修复后重新执行 G4/G5 审计。")


def build_report(project_dir):
    root = project_dir.expanduser().resolve()
    tasks = load_tasks(root)
    audit = audit_evidence(root, tasks)
    evidence_dir = root / ".tasds" / "evidence"
    state_path = root / ".tasds" / "runtime" / "state.json"
    events_path = root / ".tasds" / "runtime" / "events.jsonl"
    state = read_json(state_path, {"tasks": {}})
    if not isinstance(state, dict) or not isinstance(state.get("tasks", {}), dict):
        raise ValueError("Runtime state must be an object containing tasks")
    events, malformed = load_events(events_path)
    event_counts = Counter(item.get("event_type", "unknown") for item in events)
    task_map = {task["task_id"]: task for task in tasks}
    audit_map = {item["task_id"]: item for item in audit["tasks"]}
    rows, repairs = [], []
    telemetry_totals = {
        "prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0,
        "cost_usd": 0.0, "model_duration_ms": 0.0, "reported_tasks": 0,
        "token_reported_tasks": 0, "cost_reported_tasks": 0, "duration_reported_tasks": 0,
        "prompt_tokens_reported_tasks": 0, "completion_tokens_reported_tasks": 0,
        "total_tokens_reported_tasks": 0, "invalid_metric_values": [],
    }
    for task_id, task in sorted(task_map.items()):
        evidence = read_json(evidence_dir / f"{task_id}.json", {})
        if not isinstance(evidence, dict):
            evidence = {}
        audit_row = audit_map[task_id]
        state_item = state.get("tasks", {}).get(task_id, {})
        if not isinstance(state_item, dict):
            state_item = {}
        scoring = score_task(task, evidence, audit_row)
        risk = risk_for(audit_row, state_item)
        rows.append({
            "task_id": task_id, "title": task["title"],
            "runtime_status": state_item.get("status", "not_dispatched"),
            "G4": audit_row["G4"]["status"], "G5": audit_row["G5"]["status"],
            "risk": risk, **scoring,
            "commit_sha": evidence.get("commit_sha"),
            "changed_files_count": len(evidence.get("changed_files", []))
                if isinstance(evidence.get("changed_files"), list) else 0,
        })
        for gate in ("G4", "G5"):
            for blocker in audit_row[gate]["blockers"]:
                level, action = repair_for(blocker)
                repairs.append({
                    "task_id": task_id, "gate": gate, "severity": level,
                    "blocker": blocker, "recommended_action": action,
                })
        telemetry = evidence.get("telemetry", {})
        if isinstance(telemetry, dict) and telemetry:
            telemetry_totals["reported_tasks"] += 1
            for key in ("prompt_tokens", "completion_tokens", "total_tokens"):
                if key in telemetry:
                    value = metric_number(telemetry[key], integer=True)
                    if value is None:
                        telemetry_totals["invalid_metric_values"].append(f"{task_id}.{key}")
                    else:
                        telemetry_totals[key] += value
                        telemetry_totals[f"{key}_reported_tasks"] += 1
            if any(key in telemetry and metric_number(telemetry[key], integer=True) is not None
                   for key in ("prompt_tokens", "completion_tokens", "total_tokens")):
                telemetry_totals["token_reported_tasks"] += 1
            if "cost_usd" in telemetry:
                value = metric_number(telemetry["cost_usd"])
                if value is None:
                    telemetry_totals["invalid_metric_values"].append(f"{task_id}.cost_usd")
                else:
                    telemetry_totals["cost_reported_tasks"] += 1
                    telemetry_totals["cost_usd"] += value
            if "duration_ms" in telemetry:
                value = metric_number(telemetry["duration_ms"])
                if value is None:
                    telemetry_totals["invalid_metric_values"].append(f"{task_id}.duration_ms")
                else:
                    telemetry_totals["duration_reported_tasks"] += 1
                    telemetry_totals["model_duration_ms"] += value

    scores = [row["score"] for row in rows]
    risks = [row["risk"] for row in rows]
    overall = round(sum(scores) / len(scores), 2) if scores else None
    project_risk = max(risks, key=lambda value: RISK_ORDER[value]) if risks else "UNKNOWN"
    for key in ("prompt_tokens", "completion_tokens", "total_tokens"):
        if telemetry_totals[f"{key}_reported_tasks"] == 0:
            telemetry_totals[key] = None
    if telemetry_totals["cost_reported_tasks"] == 0:
        telemetry_totals["cost_usd"] = None
    else:
        telemetry_totals["cost_usd"] = round(telemetry_totals["cost_usd"], 6)
    if telemetry_totals["duration_reported_tasks"] == 0:
        telemetry_totals["model_duration_ms"] = None
    else:
        telemetry_totals["model_duration_ms"] = round(telemetry_totals["model_duration_ms"], 2)
    return {
        "report_version": VERSION, "project_dir": str(root), "task_count": len(rows),
        "overall_evidence_maturity_score": overall,
        "score_label": "evidence_maturity_not_code_quality",
        "project_risk": project_risk,
        "gates": {
            "G4": audit["G4"]["status"], "G5": audit["G5"]["status"],
            "G4_blockers": len(audit["G4"]["blockers"]),
            "G5_blockers": len(audit["G5"]["blockers"]),
        },
        "tasks": rows, "telemetry": telemetry_totals,
        "events": {
            "count": len(events), "by_type": dict(sorted(event_counts.items())),
            "malformed_line_numbers": malformed,
        },
        "repair_items": repairs,
        "limitations": [
            "Score measures traceable delivery evidence and gate completion, not source-code correctness or product quality.",
            "Risk is rule-based from TASK state, G4/G5 blockers and declared path-scope violations; it is not a security scan.",
            "Token/cost metrics are adapter-reported and are not independently verified by Runtime.",
            "Review/test evidence URIs are structurally checked; their remote contents and reviewer identities are not verified.",
            "Missing telemetry means unknown, not zero model usage or zero cost.",
        ],
    }


def render_markdown(report):
    lines = [
        "# TASDS 项目质量与运行观测报告", "",
        f"- 项目：{report['project_dir']}",
        f"- TASK 数量：{report['task_count']}",
        f"- 交付证据成熟度指数：**{report['overall_evidence_maturity_score'] if report['overall_evidence_maturity_score'] is not None else 'N/A'} / 100**",
        f"- 项目规则风险：**{report['project_risk']}**",
        f"- G4：**{report['gates']['G4']}**（阻塞 {report['gates']['G4_blockers']} 项）",
        f"- G5：**{report['gates']['G5']}**（阻塞 {report['gates']['G5_blockers']} 项）",
        "", "## TASK 质量证据", "",
        "| TASK | Runtime | G4 | G5 | 证据指数 | 风险 | Commit |",
        "|---|---|---|---|---:|---|---|",
    ]
    for row in report["tasks"]:
        lines.append(
            f"| {row['task_id']} | {row['runtime_status']} | {row['G4']} | {row['G5']} | "
            f"{row['score']} | {row['risk']} | {row.get('commit_sha') or '—'} |"
        )
    tel = report["telemetry"]
    lines += [
        "", "## Agent 用量与运行指标", "",
        f"- Prompt tokens：{tel['prompt_tokens'] if tel['prompt_tokens'] is not None else '未提供'}",
        f"- Completion tokens：{tel['completion_tokens'] if tel['completion_tokens'] is not None else '未提供'}",
        f"- Total tokens：{tel['total_tokens'] if tel['total_tokens'] is not None else '未提供'}",
        f"- 报告费用：USD {tel['cost_usd']:.6f}" if tel['cost_usd'] is not None else "- 报告费用：未提供",
        f"- 模型侧耗时：{tel['model_duration_ms']:.2f} ms" if tel['model_duration_ms'] is not None else "- 模型侧耗时：未提供",
        f"- 提供用量数据的 TASK：{tel['reported_tasks']}",
        f"- 运行事件：{report['events']['count']}",
        f"- 事件类型：{json.dumps(report['events']['by_type'], ensure_ascii=False)}",
        "", "## 优先修复项", "",
    ]
    if report["repair_items"]:
        for index, item in enumerate(report["repair_items"], 1):
            lines.append(
                f"{index}. **[{item['severity']}] {item['task_id']} / {item['gate']}**："
                f"{item['blocker']}；建议：{item['recommended_action']}"
            )
    else:
        lines.append("当前 G4/G5 审计未发现待修复阻塞项。")
    lines += ["", "## 指标解释与限制", ""]
    lines.extend("- " + item for item in report["limitations"])
    return "\n".join(lines) + "\n"


def render_repair_plan(report):
    lines = [
        "# TASDS 质量修复计划", "",
        "本清单由 G4/G5 审计阻塞项生成。它是待负责人确认的修复建议，不会自动修改 TASK 合同或代码。", "",
    ]
    if not report["repair_items"]:
        lines.append("暂无 G4/G5 阻塞项。")
    else:
        lines += [
            "| 优先级 | TASK | 门禁 | 阻塞项 | 建议动作 |",
            "|---|---|---|---|---|",
        ]
        for item in report["repair_items"]:
            lines.append(
                f"| {item['severity']} | {item['task_id']} | {item['gate']} | "
                f"{item['blocker']} | {item['recommended_action']} |"
            )
    lines += [
        "", "## 执行规则", "",
        "- 先由负责人确认修复范围和责任角色。",
        "- 修复不得扩大原 TASK 的授权路径范围。",
        "- 修复后重新运行测试、独立审查及 G4/G5 审计。",
        "- 不得通过删除需求、降低验收标准或伪造证据清除阻塞项。", "",
    ]
    return "\n".join(lines)


def main():
    parser = argparse.ArgumentParser(description="TASDS quality, risk and observability report")
    parser.add_argument("command", choices=("report",))
    parser.add_argument("--project-dir", type=Path, default=Path.cwd())
    parser.add_argument("--strict", action="store_true", help="return non-zero if project risk is HIGH or CRITICAL")
    args = parser.parse_args()
    try:
        report = build_report(args.project_dir)
        root = args.project_dir.expanduser().resolve()
        (root / "QUALITY-REPORT.md").write_text(render_markdown(report), encoding="utf-8")
        (root / "QUALITY-REPAIR-PLAN.md").write_text(render_repair_plan(report), encoding="utf-8")
        target = root / ".tasds" / "quality-report.json"
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print(f"Quality evidence score: {report['overall_evidence_maturity_score']}")
        print(f"Project risk: {report['project_risk']}")
        print(f"G4: {report['gates']['G4']}; G5: {report['gates']['G5']}")
        print(f"Report: {root / 'QUALITY-REPORT.md'}")
        print(f"Repair plan: {root / 'QUALITY-REPAIR-PLAN.md'}")
        if args.strict and report["project_risk"] in ("HIGH", "CRITICAL"):
            return 1
        return 0
    except (OSError, ValueError) as exc:
        print(f"TASDS quality error: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
