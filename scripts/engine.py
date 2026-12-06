#!/usr/bin/env python3
"""Plan TASDS task execution and audit evidence for G4/G5. Never executes task commands."""
from __future__ import annotations
import argparse
import fnmatch
import json
import re
import sys
from pathlib import Path, PurePosixPath

TASK_RE = re.compile(r"^TASK-\d{3,}$")
REQ_RE = re.compile(r"^REQ-\d{3,}$")
AC_RE = re.compile(r"^AC-\d{3,}$")
TEST_RE = re.compile(r"^TEST-\d{3,}$")
SHA_RE = re.compile(r"^[0-9a-fA-F]{7,40}$")
ROLES = {"product_manager", "architect", "backend", "frontend", "fullstack", "data", "qa", "security", "devops", "mobile", "docs"}


def read_json(path):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ValueError(f"无法读取 {path}: {exc}") from exc


def safe_pattern(value):
    if not isinstance(value, str) or not value.strip() or "\\" in value:
        return False
    p = PurePosixPath(value)
    return not p.is_absolute() and all(part not in ("", ".", "..") for part in p.parts)


def safe_file(value):
    return safe_pattern(value) and not any(char in value for char in ("*", "?", "["))


def load_tasks(project_dir):
    folder = project_dir / ".tasds" / "tasks"
    if not folder.is_dir():
        raise ValueError(f"缺少任务目录：{folder}")
    paths = sorted(folder.glob("TASK-*.json"))
    if not paths:
        raise ValueError(f"任务目录没有 TASK-*.json：{folder}")
    tasks, seen, errors = [], set(), []
    for path in paths:
        data = read_json(path)
        if not isinstance(data, dict):
            errors.append(f"{path.name}: 顶层必须是 JSON object")
            continue
        tid = data.get("task_id")
        if not isinstance(tid, str) or not TASK_RE.fullmatch(tid):
            errors.append(f"{path.name}: task_id 格式无效")
            continue
        if tid in seen:
            errors.append(f"重复 task_id：{tid}")
        seen.add(tid)
        if path.stem != tid:
            errors.append(f"{path.name}: 文件名须与 task_id 一致")
        for key in ("title", "owner_role"):
            if not isinstance(data.get(key), str) or not data[key].strip():
                errors.append(f"{tid}: {key} 必须为非空字符串")
        if data.get("owner_role") not in ROLES:
            errors.append(f"{tid}: owner_role 不在角色目录中")
        for key, pattern in (("requirement_ids", REQ_RE), ("acceptance_criteria", AC_RE)):
            value = data.get(key)
            if not isinstance(value, list) or not value or not all(isinstance(x, str) and pattern.fullmatch(x) for x in value):
                errors.append(f"{tid}: {key} 必须为非空且格式正确的 ID 数组")
        deps = data.get("depends_on", [])
        if not isinstance(deps, list) or not all(isinstance(x, str) and TASK_RE.fullmatch(x) for x in deps):
            errors.append(f"{tid}: depends_on 必须为 TASK ID 数组")
        for key in ("allowed_paths", "forbidden_paths"):
            value = data.get(key, [])
            if not isinstance(value, list) or not all(safe_pattern(x) for x in value):
                errors.append(f"{tid}: {key} 必须为安全的相对路径 glob 数组")
        if not isinstance(data.get("allowed_paths"), list) or not data["allowed_paths"]:
            errors.append(f"{tid}: allowed_paths 不可为空")
        tests = data.get("tests")
        if not isinstance(tests, list) or not tests:
            errors.append(f"{tid}: tests 必须为非空数组")
        else:
            test_ids = []
            for item in tests:
                if not isinstance(item, dict) or not isinstance(item.get("test_id"), str) or not TEST_RE.fullmatch(item["test_id"]):
                    errors.append(f"{tid}: tests 中存在非法 test_id")
                    continue
                test_ids.append(item["test_id"])
                if not isinstance(item.get("command"), str) or not item["command"].strip():
                    errors.append(f"{tid}/{item['test_id']}: 缺少 command")
                if not isinstance(item.get("required", True), bool):
                    errors.append(f"{tid}/{item['test_id']}: required 必须为布尔值")
            if len(test_ids) != len(set(test_ids)):
                errors.append(f"{tid}: test_id 不得重复")
        tasks.append(data)
    if errors:
        raise ValueError("任务契约校验失败：\n- " + "\n- ".join(errors))
    return tasks


def build_plan(tasks):
    by_id = {t["task_id"]: t for t in tasks}
    errors = []
    for task in tasks:
        for dep in task.get("depends_on", []):
            if dep not in by_id:
                errors.append(f"{task['task_id']} 依赖不存在的任务 {dep}")
            elif dep == task["task_id"]:
                errors.append(f"{task['task_id']} 不可依赖自身")
    if errors:
        raise ValueError("依赖检查失败：\n- " + "\n- ".join(errors))
    indegree = {tid: 0 for tid in by_id}
    children = {tid: [] for tid in by_id}
    for task in tasks:
        for dep in task.get("depends_on", []):
            indegree[task["task_id"]] += 1
            children[dep].append(task["task_id"])
    ready = sorted(tid for tid, count in indegree.items() if count == 0)
    waves, order = {}, []
    while ready:
        current, ready = ready, []
        for tid in current:
            order.append(tid)
            deps = by_id[tid].get("depends_on", [])
            waves[tid] = max((waves[d] for d in deps), default=-1) + 1
            for child in sorted(children[tid]):
                indegree[child] -= 1
                if indegree[child] == 0:
                    ready.append(child)
        ready.sort()
    if len(order) != len(tasks):
        cyclic = sorted(tid for tid, count in indegree.items() if count)
        raise ValueError("检测到循环依赖：" + ", ".join(cyclic))
    items = []
    for i, tid in enumerate(order, 1):
        task = by_id[tid]
        items.append({
            "sequence": i, "wave": waves[tid], "task_id": tid, "title": task["title"],
            "owner_role": task["owner_role"], "requirement_ids": task["requirement_ids"],
            "depends_on": task.get("depends_on", []), "allowed_paths": task["allowed_paths"],
            "forbidden_paths": task.get("forbidden_paths", []),
            "acceptance_criteria": task["acceptance_criteria"],
            "required_tests": [x["test_id"] for x in task["tests"] if x.get("required", True)]
        })
    return {
        "task_count": len(items),
        "execution_order": items,
        "parallel_waves": [[x["task_id"] for x in items if x["wave"] == w] for w in sorted(set(x["wave"] for x in items))]
    }


def render_plan(plan):
    lines = [
        "# TASDS Agent 执行计划", "",
        f"- 任务总数：{plan['task_count']}",
        "- 同一 Wave 无显式依赖，可评估并行；仍须检查文件范围和共享资源冲突。",
        "- 此计划不执行代码命令、Git 操作或部署。",
        "", "| 顺序 | Wave | TASK | 负责角色 | 需求 | 依赖 |", "|---:|---:|---|---|---|---|"
    ]
    for x in plan["execution_order"]:
        lines.append(f"| {x['sequence']} | {x['wave']} | {x['task_id']} — {x['title']} | {x['owner_role']} | {', '.join(x['requirement_ids'])} | {', '.join(x['depends_on']) or '无'} |")
    lines += ["", "## Agent 执行约束", "",
        "- 只能修改 allowed_paths 匹配的文件，不得命中 forbidden_paths。",
        "- 每个 TASK 是一个独立、可审查、可回滚的变更单元。",
        "- 先读取关联需求和设计，再编写/更新测试并实施。",
        "- 完成后提交真实执行证据；未运行的测试标记 not_run。",
        "- 不能仅凭代码生成完成将任务标记为 DONE。", ""]
    return "\n".join(lines)


def path_violations(task, changed_files):
    errors = []
    allowed, forbidden = task["allowed_paths"], task.get("forbidden_paths", [])
    for path in changed_files:
        if not safe_file(path):
            errors.append(f"非法或不安全的 changed_file 路径：{path}")
        elif any(fnmatch.fnmatchcase(path, p) for p in forbidden):
            errors.append(f"命中禁止修改路径：{path}")
        elif not any(fnmatch.fnmatchcase(path, p) for p in allowed):
            errors.append(f"超出 allowed_paths：{path}")
    return errors


def audit_evidence(project_dir, tasks):
    evidence_dir = project_dir / ".tasds" / "evidence"
    task_results, g4_all, g5_all = [], [], []
    for task in tasks:
        tid = task["task_id"]
        path = evidence_dir / f"{tid}.json"
        g4, g5, evidence = [], [], None
        if not path.is_file():
            g4.append("缺少执行证据文件")
            g5.append("缺少测试与验收证据文件")
        else:
            try:
                evidence = read_json(path)
                if not isinstance(evidence, dict):
                    raise ValueError("证据顶层必须为 JSON object")
            except ValueError as exc:
                g4.append(str(exc))
                g5.append("证据文件不可解析")
                evidence = None
        if evidence is not None:
            if evidence.get("task_id") != tid:
                g4.append("证据中的 task_id 与任务不一致")
            if not isinstance(evidence.get("commit_sha"), str) or not SHA_RE.fullmatch(evidence["commit_sha"]):
                g4.append("缺少有效 commit_sha")
            branch = evidence.get("branch")
            if not isinstance(branch, str) or not branch.strip() or branch in ("main", "master"):
                g4.append("必须记录非主分支 branch")
            changed = evidence.get("changed_files")
            if not isinstance(changed, list) or not changed:
                g4.append("changed_files 必须为非空数组")
            else:
                g4.extend(path_violations(task, changed))
            review = evidence.get("review")
            if not isinstance(review, dict):
                g4.append("缺少 review 对象")
            else:
                if review.get("status") != "approved":
                    g4.append("代码审查尚未批准")
                if not isinstance(review.get("reviewer"), str) or not review["reviewer"].strip():
                    g4.append("缺少审查者")
                if not isinstance(review.get("evidence_uri"), str) or not review["evidence_uri"].strip():
                    g4.append("缺少审查证据")
                findings = review.get("findings", [])
                if not isinstance(findings, list):
                    g4.append("review.findings 必须为数组")
                elif any(isinstance(x, dict) and x.get("status") in ("open", "unresolved") for x in findings):
                    g4.append("仍存在未解决的审查问题")

            runs = evidence.get("test_runs", [])
            if not isinstance(runs, list):
                g5.append("test_runs 必须为数组")
                runs = []
            run_map = {x.get("test_id"): x for x in runs if isinstance(x, dict)}
            for spec in task["tests"]:
                if not spec.get("required", True):
                    continue
                result = run_map.get(spec["test_id"])
                if not isinstance(result, dict):
                    g5.append(f"{spec['test_id']} 缺少运行结果")
                elif result.get("status") != "passed":
                    g5.append(f"{spec['test_id']} 状态不是 passed")
                elif not isinstance(result.get("evidence_uri"), str) or not result["evidence_uri"].strip():
                    g5.append(f"{spec['test_id']} 缺少测试证据")
            acceptance = evidence.get("acceptance", [])
            if not isinstance(acceptance, list):
                g5.append("acceptance 必须为数组")
                acceptance = []
            ac_map = {x.get("criterion_id"): x for x in acceptance if isinstance(x, dict)}
            for ac in task["acceptance_criteria"]:
                result = ac_map.get(ac)
                if not isinstance(result, dict):
                    g5.append(f"{ac} 缺少验收记录")
                elif result.get("status") != "passed":
                    g5.append(f"{ac} 未通过")
                elif not isinstance(result.get("evidence_uri"), str) or not result["evidence_uri"].strip():
                    g5.append(f"{ac} 缺少验收证据")
        task_results.append({
            "task_id": tid,
            "G4": {"status": "PASS" if not g4 else "BLOCKED", "blockers": g4},
            "G5": {"status": "PASS" if not g5 else "BLOCKED", "blockers": g5}
        })
        g4_all.extend(f"{tid}: {x}" for x in g4)
        g5_all.extend(f"{tid}: {x}" for x in g5)
    return {
        "task_count": len(tasks),
        "G4": {"status": "PASS" if tasks and not g4_all else "BLOCKED", "blockers": g4_all},
        "G5": {"status": "PASS" if tasks and not g5_all else "BLOCKED", "blockers": g5_all},
        "tasks": task_results,
        "limitations": [
            "只校验声明的变更文件与证据结构，不会自行读取 Git diff 或远端 commit 内容。",
            "测试状态/链接由 Agent 或 CI 提供；引擎不执行 TASK 中的命令，也不验证证据 URL 内容。",
            "G4/G5 PASS 不替代独立审查、CI 状态核验或 G6 发布授权。"
        ]
    }


def render_audit(report):
    lines = [
        "# TASDS 工程执行证据审计", "",
        f"- 任务数量：{report['task_count']}", "",
        "| 门禁 | 状态 | 阻塞项 |", "|---|---|---|",
        f"| G4 代码审查 | **{report['G4']['status']}** | {'；'.join(report['G4']['blockers']) or '无'} |",
        f"| G5 测试验收 | **{report['G5']['status']}** | {'；'.join(report['G5']['blockers']) or '无'} |",
        "", "## 逐任务结果", "", "| TASK | G4 | G5 |", "|---|---|---|"
    ]
    for x in report["tasks"]:
        lines.append(f"| {x['task_id']} | {x['G4']['status']} | {x['G5']['status']} |")
    lines += ["", "## 审计边界", ""]
    lines.extend("- " + x for x in report["limitations"])
    return "\n".join(lines) + "\n"


def main():
    parser = argparse.ArgumentParser(description="TASDS task planning and evidence audit.")
    sub = parser.add_subparsers(dest="command", required=True)
    plan = sub.add_parser("plan", help="生成任务依赖与 Agent 执行计划")
    plan.add_argument("--project-dir", type=Path, required=True)
    plan.add_argument("--report", type=Path)
    audit = sub.add_parser("audit", help="审计 G4 代码审查和 G5 测试验收证据")
    audit.add_argument("--project-dir", type=Path, required=True)
    audit.add_argument("--gate", choices=("G4", "G5"))
    args = parser.parse_args()
    root = args.project_dir.expanduser().resolve()
    try:
        tasks = load_tasks(root)
        if args.command == "plan":
            result = build_plan(tasks)
            report_path = args.report or root / "EXECUTION-PLAN.md"
            report_path.write_text(render_plan(result), encoding="utf-8")
            (root / ".tasds" / "execution-plan.json").write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
            print(f"TASDS plan: PASS ({result['task_count']} tasks)")
            for index, wave in enumerate(result["parallel_waves"]):
                print(f"Wave {index}: {', '.join(wave)}")
            print(f"Report: {report_path}")
            return 0
        result = audit_evidence(root, tasks)
        (root / "ENGINEERING-AUDIT.md").write_text(render_audit(result), encoding="utf-8")
        (root / ".tasds" / "engineering-audit.json").write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print(f"G4: {result['G4']['status']}; G5: {result['G5']['status']}")
        print(f"Report: {root / 'ENGINEERING-AUDIT.md'}")
        if args.gate and result[args.gate]["status"] != "PASS":
            return 1
        return 0
    except (OSError, ValueError) as exc:
        print(f"TASDS engine: ERROR — {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
