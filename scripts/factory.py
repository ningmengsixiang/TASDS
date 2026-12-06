#!/usr/bin/env python3
"""TASDS multi-project factory registry, assignment and guarded Agent dispatch."""
from __future__ import annotations

import argparse
import html
import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path

import runtime as tasds_runtime
import collaboration as tasds_collaboration

VERSION = "1.9.0"


def stamp():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def read(path, default=None):
    if not path.is_file():
        return default
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ValueError(f"Cannot read {path}: {exc}") from exc


def write(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_suffix(path.suffix + ".tmp")
    temp.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    os.replace(temp, path)


def rp(workspace):
    return workspace.expanduser().resolve() / ".tasds-factory" / "factory.json"


def factory_dir(workspace):
    return workspace.expanduser().resolve() / ".tasds-factory"


def load(workspace):
    data = read(rp(workspace))
    if not isinstance(data, dict):
        raise ValueError("Factory not initialized; run factory.py init first")
    data.setdefault("projects", [])
    data.setdefault("agents", [])
    data.setdefault("policies", {"auto_dispatch": False, "human_approval_required": True})
    if data["policies"].get("auto_dispatch") is not False or data["policies"].get("human_approval_required") is not True:
        raise ValueError("Factory policy must keep auto_dispatch=false and human_approval_required=true")
    return data


def init(workspace):
    path = rp(workspace)
    if path.exists():
        raise ValueError(f"Factory registry already exists: {path}")
    write(path, {
        "schema_version": "1.0",
        "tasds_version": VERSION,
        "created_at": stamp(),
        "projects": [],
        "agents": [],
        "policies": {"auto_dispatch": False, "human_approval_required": True},
    })
    tasds_collaboration.init(workspace)
    return path


def add_project(workspace, project_dir, project_id):
    registry = load(workspace)
    root = project_dir.expanduser().resolve()
    if not root.is_dir() or not (root / ".tasds" / "tasks").is_dir():
        raise ValueError("Project must exist and contain .tasds/tasks/")
    if not project_id.strip() or any(p["project_id"] == project_id for p in registry["projects"]):
        raise ValueError("Project ID must be non-empty and unique")
    registry["projects"].append({
        "project_id": project_id, "path": str(root), "status": "active", "registered_at": stamp(),
    })
    write(rp(workspace), registry)


def reject_secrets(value, path="agent"):
    forbidden_fragments = ("api_key", "apikey", "token", "secret", "password", "credential")
    if isinstance(value, dict):
        for key, child in value.items():
            normalized = str(key).lower().replace("-", "_")
            if any(fragment in normalized for fragment in forbidden_fragments):
                raise ValueError(f"Do not store credentials in factory registry ({path}.{key})")
            reject_secrets(child, f"{path}.{key}")
    elif isinstance(value, list):
        for index, child in enumerate(value):
            reject_secrets(child, f"{path}[{index}]")


def add_agent(workspace, agent):
    registry = load(workspace)
    required = (
        "agent_id", "role", "capabilities", "provider", "model",
        "max_concurrency", "hourly_cost_usd",
    )
    if not isinstance(agent, dict) or any(key not in agent for key in required):
        raise ValueError("Agent profile is missing required fields")
    reject_secrets(agent)
    if not isinstance(agent["agent_id"], str) or not agent["agent_id"].strip():
        raise ValueError("agent_id must be non-empty")
    if any(item["agent_id"] == agent["agent_id"] for item in registry["agents"]):
        raise ValueError("Duplicate agent_id")
    if not isinstance(agent["capabilities"], list) or not all(isinstance(item, str) for item in agent["capabilities"]):
        raise ValueError("capabilities must be a string array")
    if not isinstance(agent["max_concurrency"], int) or isinstance(agent["max_concurrency"], bool) or agent["max_concurrency"] < 1:
        raise ValueError("max_concurrency must be a positive integer")
    rate = agent["hourly_cost_usd"]
    if not isinstance(rate, (int, float)) or isinstance(rate, bool) or rate < 0:
        raise ValueError("hourly_cost_usd must be a non-negative number")
    executable = agent.get("adapter_executable")
    if executable is not None and (not isinstance(executable, str) or not Path(executable).is_absolute()):
        raise ValueError("adapter_executable, when provided, must be an absolute path")
    item = {**agent, "status": agent.get("status", "active"), "registered_at": stamp()}
    if item["status"] not in ("active", "disabled"):
        raise ValueError("Agent status must be active or disabled")
    registry["agents"].append(item)
    write(rp(workspace), registry)


def bind_adapter(workspace, agent_id, executable):
    registry = load(workspace)
    target = Path(executable).expanduser()
    if not target.is_absolute() or not target.is_file() or not os.access(target, os.X_OK):
        raise ValueError("Adapter executable must be an existing executable absolute path")
    agent = next((item for item in registry["agents"] if item["agent_id"] == agent_id), None)
    if not agent:
        raise ValueError(f"Unknown Agent: {agent_id}")
    agent["adapter_executable"] = str(target.resolve())
    agent["adapter_bound_at"] = stamp()
    write(rp(workspace), registry)
    return agent


def tasks(project):
    root = Path(project["path"])
    result = []
    for path in sorted((root / ".tasds" / "tasks").glob("TASK-*.json")):
        task = read(path)
        if not isinstance(task, dict) or not isinstance(task.get("task_id"), str):
            raise ValueError(f"Invalid TASK contract: {path}")
        evidence = read(root / ".tasds" / "evidence" / f'{task["task_id"]}.json', {})
        result.append((task, evidence if isinstance(evidence, dict) else {}))
    return result


def plan(workspace):
    registry = load(workspace)
    agents = [agent for agent in registry["agents"] if agent.get("status", "active") == "active"]
    loads = {agent["agent_id"]: 0 for agent in agents}
    output = factory_dir(workspace) / "assignment-plan.json"
    previous = read(output, {"assignments": []})
    previous_rows = {
        row.get("assignment_id"): row for row in previous.get("assignments", [])
        if isinstance(row, dict) and row.get("assignment_id")
    } if isinstance(previous, dict) else {}
    rows = []
    preserved = {"APPROVED", "RUNNING", "COLLAB_REVIEW", "BLOCKED_REVIEW", "FAILED", "BLOCKED_GATES", "SUCCEEDED"}
    collab_config = tasds_collaboration.load(workspace)

    def reserve(agent_id):
        if agent_id in loads:
            loads[agent_id] += 1

    for project in registry["projects"]:
        if project.get("status", "active") != "active":
            continue
        project_root = Path(project["path"])
        task_rows = tasks(project)
        runtime_state = read(project_root / ".tasds" / "runtime" / "state.json", {"tasks": {}})
        runtime_tasks = runtime_state.get("tasks", {}) if isinstance(runtime_state, dict) else {}
        completed = set()
        for candidate_task, candidate_evidence in task_rows:
            candidate_id = candidate_task["task_id"]
            candidate_assignment_id = f'{project["project_id"]}:{candidate_id}'
            candidate_prior = previous_rows.get(candidate_assignment_id, {})
            candidate_runtime = runtime_tasks.get(candidate_id, {})
            candidate_hash = tasds_runtime.task_hash(candidate_task)
            if (
                candidate_evidence
                and candidate_runtime.get("task_sha256") == candidate_hash
                and candidate_runtime.get("status") == "succeeded"
                and candidate_prior.get("status") == "SUCCEEDED"
                and candidate_prior.get("task_sha256") == candidate_hash
            ):
                completed.add(candidate_id)

        for task, evidence in task_rows:
            task_id = task["task_id"]
            assignment_id = f'{project["project_id"]}:{task_id}'
            digest = tasds_runtime.task_hash(task)
            base = {
                "assignment_id": assignment_id,
                "project_id": project["project_id"],
                "task_id": task_id,
                "title": task.get("title", ""),
                "owner_role": task.get("owner_role"),
                "task_sha256": digest,
            }
            prior = previous_rows.get(assignment_id, {})
            same_contract = prior.get("task_sha256") == digest
            runtime_item = runtime_tasks.get(task_id, {})
            runtime_status = runtime_item.get("status") if runtime_item.get("task_sha256") == digest else "contract_changed"
            dependencies_ready = all(dependency in completed for dependency in task.get("depends_on", []))

            if not dependencies_ready and runtime_status != "running":
                rows.append({**base, "status": "BLOCKED_DEPENDENCY"})
                continue

            if evidence:
                if same_contract and prior.get("status") in preserved:
                    rows.append({**base, **prior})
                elif runtime_status == "succeeded":
                    required = tasds_collaboration.required_review_roles(collab_config, task)
                    rows.append({
                        **base,
                        "status": "COLLAB_REVIEW" if required else "SUCCEEDED",
                        "required_review_roles": required,
                        "reconciled_from_runtime": True,
                    })
                else:
                    rows.append({**base, "status": "EVIDENCE_PRESENT"})
                continue

            if runtime_status == "running":
                assigned = prior.get("assigned_agent_id")
                reserve(assigned)
                rows.append({**base, **prior, "status": "RUNNING"})
                continue
            if runtime_status == "succeeded":
                rows.append({**base, **prior, "status": "EVIDENCE_MISSING"})
                continue
            if same_contract and prior.get("status") in preserved and prior.get("status") != "SUCCEEDED":
                reserve(prior.get("assigned_agent_id"))
                rows.append({**base, **prior})
                continue

            candidates = [
                agent for agent in agents
                if agent["role"] == task.get("owner_role")
                and loads[agent["agent_id"]] < agent["max_concurrency"]
            ]
            candidates.sort(key=lambda agent: (
                loads[agent["agent_id"]] / agent["max_concurrency"],
                agent["hourly_cost_usd"], agent["agent_id"],
            ))
            if not candidates:
                rows.append({**base, "status": "UNASSIGNED"})
                continue
            selected = candidates[0]
            loads[selected["agent_id"]] += 1
            rows.append({
                **base, "status": "RECOMMENDED",
                "recommended_agent_id": selected["agent_id"],
                "candidate_agent_ids": [agent["agent_id"] for agent in candidates],
            })
    result = {
        "plan_version": "1.3",
        "generated_at": stamp(),
        "dispatch_enabled": False,
        "human_approval_required": True,
        "assignments": rows,
        "workload": loads,
    }
    write(output, result)
    return result, output

def project_task_for_factory(workspace, assignment_id):
    plan_data = read(factory_dir(workspace) / "assignment-plan.json")
    row = next((item for item in plan_data.get("assignments", []) if item.get("assignment_id") == assignment_id), None) if isinstance(plan_data, dict) else None
    if not row:
        raise ValueError(f"Unknown assignment: {assignment_id}")
    registry = load(workspace)
    project = next((item for item in registry["projects"] if item["project_id"] == row.get("project_id")), None)
    if not project:
        raise ValueError("Assignment project is no longer registered")
    task = read(Path(project["path"]) / ".tasds" / "tasks" / f'{row["task_id"]}.json')
    if not isinstance(task, dict):
        raise ValueError("TASK contract missing")
    return plan_data, row, project, task


def approve(workspace, assignment_id, approver, confirm, agent_id=None):
    if confirm != f"APPROVE {assignment_id}":
        raise ValueError("Exact confirmation phrase required")
    if not approver.strip():
        raise ValueError("Approver must be non-empty")
    path = factory_dir(workspace) / "assignment-plan.json"
    data = read(path)
    assignment = next(
        (item for item in data.get("assignments", []) if item["assignment_id"] == assignment_id),
        None,
    ) if isinstance(data, dict) else None
    if not assignment or assignment["status"] != "RECOMMENDED":
        raise ValueError("Only RECOMMENDED assignments can be approved")
    _, current_row, _, current_task = project_task_for_factory(workspace, assignment_id)
    if current_row.get("task_sha256") != tasds_runtime.task_hash(current_task):
        raise ValueError("TASK contract changed; regenerate the plan before approval")
    chosen = agent_id or assignment.get("recommended_agent_id")
    if chosen not in assignment.get("candidate_agent_ids", []):
        raise ValueError("Selected Agent is not in the current candidate list")
    registry = load(workspace)
    agent = next((item for item in registry["agents"] if item["agent_id"] == chosen), None)
    if not agent or agent.get("status", "active") != "active":
        raise ValueError("Selected Agent is not active")
    if agent.get("role") != assignment.get("owner_role"):
        raise ValueError("Selected Agent role does not match TASK owner_role")
    assignment.update({
        "status": "APPROVED",
        "assigned_agent_id": chosen,
        "approved_by": approver,
        "approved_at": stamp(),
    })
    write(path, data)
    log = factory_dir(workspace) / "approvals.jsonl"
    with log.open("a", encoding="utf-8") as stream:
        stream.write(json.dumps({
            "assignment_id": assignment_id, "agent_id": chosen,
            "approver": approver, "approved_at": assignment["approved_at"],
        }, ensure_ascii=False) + "\n")
    return assignment


def dispatch_assignment(workspace, assignment_id, agent_id=None, execute=False, confirm=None, claim_token=None):
    """Invoke the project's existing TASDS Runtime only for a human-approved assignment."""
    lock_path = factory_dir(workspace) / "dispatch.lock"
    lock_path.parent.mkdir(parents=True, exist_ok=True)
    try:
        with lock_path.open("x", encoding="utf-8") as stream:
            json.dump({"started_at": stamp(), "pid": os.getpid()}, stream)
    except FileExistsError as exc:
        raise RuntimeError("Factory dispatch is locked; inspect stale lock before removal") from exc
    try:
        plan_path = factory_dir(workspace) / "assignment-plan.json"
        plan_data = read(plan_path)
        item = next(
            (row for row in plan_data.get("assignments", []) if row["assignment_id"] == assignment_id),
            None,
        ) if isinstance(plan_data, dict) else None
        if not item or item.get("status") != "APPROVED":
            raise ValueError("Assignment must be APPROVED before dispatch")
        selected = agent_id or item.get("assigned_agent_id")
        if selected != item.get("assigned_agent_id"):
            raise ValueError("Dispatch Agent must match the approved Agent")
        if confirm != f"DISPATCH {assignment_id} TO {selected}" and execute:
            raise ValueError(f'Exact confirmation required: DISPATCH {assignment_id} TO {selected}')
        registry = load(workspace)
        agent = next((a for a in registry["agents"] if a["agent_id"] == selected), None)
        project = next((p for p in registry["projects"] if p["project_id"] == item["project_id"]), None)
        if not agent or not project:
            raise ValueError("Approved Agent or project registration no longer exists")
        if agent.get("status", "active") != "active" or agent.get("role") != item.get("owner_role"):
            raise ValueError("Approved Agent is inactive or no longer matches TASK role")
        if not agent.get("adapter_executable"):
            raise ValueError("Agent profile must declare adapter_executable before dispatch")
        project_root = Path(project["path"]).expanduser().resolve()
        task_file = project_root / ".tasds" / "tasks" / f'{item["task_id"]}.json'
        task = read(task_file)
        if not isinstance(task, dict) or task.get("owner_role") != agent.get("role"):
            raise ValueError("TASK contract missing or owner_role changed; regenerate and re-approve assignment")
        if item.get("task_sha256") != tasds_runtime.task_hash(task):
            raise ValueError("TASK contract changed after approval; regenerate the plan and re-approve")
        runtime_config = tasds_runtime.config(project_root)
        execution = runtime_config["execution"]
        configured = Path(execution["adapter"]["executable"]).expanduser()
        registered = Path(agent["adapter_executable"]).expanduser()
        if not configured.is_absolute() or configured.resolve() != registered.resolve():
            raise ValueError("Project Runtime adapter executable does not match the approved Agent profile")
        if not execute:
            preview = tasds_runtime.dispatch(project_root, item["task_id"], execute=False)
            return {"mode": "dry_run", "assignment_id": assignment_id, "agent_id": selected, "runtime": preview}
        if not execution.get("enabled"):
            raise ValueError("Project Runtime execution.enabled=false; owner must explicitly enable it")
        tasds_collaboration.validate_dispatch_claim(workspace, assignment_id, selected, claim_token)
        collab_config = tasds_collaboration.load(workspace)
        required_reviews = tasds_collaboration.required_review_roles(collab_config, task)
        item.update({
            "status": "RUNNING", "dispatch_started_at": stamp(),
            "required_review_roles": required_reviews,
        })
        write(plan_path, plan_data)
        event_log = factory_dir(workspace) / "dispatch-events.jsonl"
        with event_log.open("a", encoding="utf-8") as stream:
            stream.write(json.dumps({"event": "dispatch.started", "assignment_id": assignment_id, "agent_id": selected, "timestamp": item["dispatch_started_at"]}) + "\n")
        try:
            result = tasds_runtime.dispatch(
                project_root, item["task_id"], execute=True,
                confirm=f'RUN {item["task_id"]}',
            )
            status = (
                "COLLAB_REVIEW" if result.get("status") == "succeeded" and required_reviews
                else "SUCCEEDED" if result.get("status") == "succeeded"
                else "BLOCKED_GATES"
            )
            item.update({
                "status": status, "dispatch_finished_at": stamp(),
                "runtime_result": result,
            })
            write(plan_path, plan_data)
            with event_log.open("a", encoding="utf-8") as stream:
                stream.write(json.dumps({
                    "event": "dispatch.completed", "assignment_id": assignment_id,
                    "agent_id": selected, "status": status, "timestamp": item["dispatch_finished_at"],
                    "commit_sha": result.get("commit_sha"),
                }) + "\n")
            tasds_collaboration.release_dispatch_claim(workspace, assignment_id, selected, claim_token, status)
            return {
                "mode": "executed", "assignment_id": assignment_id, "agent_id": selected,
                **result, "factory_status": status, "required_review_roles": required_reviews,
            }
        except Exception as exc:
            item.update({"status": "FAILED", "dispatch_finished_at": stamp(), "error": str(exc)})
            write(plan_path, plan_data)
            with event_log.open("a", encoding="utf-8") as stream:
                stream.write(json.dumps({
                    "event": "dispatch.failed", "assignment_id": assignment_id,
                    "agent_id": selected, "timestamp": item["dispatch_finished_at"],
                    "error_type": type(exc).__name__,
                }) + "\n")
            tasds_collaboration.release_dispatch_claim(workspace, assignment_id, selected, claim_token, "FAILED")
            raise
    finally:
        lock_path.unlink(missing_ok=True)


def portfolio(workspace):
    registry = load(workspace)
    projects = []
    for project in registry["projects"]:
        rows = tasks(project)
        projects.append({
            "project_id": project["project_id"], "path": project["path"],
            "task_count": len(rows),
            "evidenced_task_count": sum(bool(evidence) for _, evidence in rows),
        })
    agents = [{
        key: agent.get(key) for key in (
            "agent_id", "role", "provider", "model", "status", "max_concurrency",
            "hourly_cost_usd",
        )
    } for agent in registry["agents"]]
    return {
        "generated_at": stamp(), "project_count": len(projects),
        "agent_count": len(agents), "projects": projects, "agents": agents,
        "limitations": [
            "Evidence file presence is not G4/G5 PASS.",
            "Registered rates are not actual billing; no task hours are collected.",
            "Agent dispatch uses the project's configured TASDS Runtime adapter; no provider-specific API is bundled.",
        ],
    }


def page(report):
    cards = "".join(
        "<article><h2>" + html.escape(project["project_id"]) + "</h2><p>"
        + str(project["evidenced_task_count"]) + "/" + str(project["task_count"])
        + " tasks evidenced</p><small>" + html.escape(project["path"]) + "</small></article>"
        for project in report["projects"]
    )
    notes = "".join("<li>" + html.escape(note) + "</li>" for note in report["limitations"])
    return (
        '<!doctype html><html lang="zh-CN"><meta charset="utf-8"><meta name="viewport" content="width=device-width">'
        "<title>TASDS Factory</title><style>body{font:16px system-ui;margin:3rem;background:#f5f5f2;color:#20231f}"
        "main{max-width:1000px;margin:auto}section{display:grid;grid-template-columns:repeat(auto-fit,minmax(260px,1fr));gap:1rem}"
        "article{background:white;padding:1.3rem;border-radius:12px}small{overflow-wrap:anywhere;color:#666}</style><main>"
        "<h1>TASDS Factory Control Center</h1><p>" + str(report["project_count"]) + " projects · "
        + str(report["agent_count"]) + " agents</p><section>" + cards
        + "</section><h2>Governance boundaries</h2><ul>" + notes + "</ul></main></html>"
    )


def main():
    parser = argparse.ArgumentParser(description="TASDS factory registry, planner and guarded Agent dispatch")
    sub = parser.add_subparsers(dest="command", required=True)
    for name in ("init", "report", "dashboard", "plan"):
        command = sub.add_parser(name)
        command.add_argument("--workspace-dir", type=Path, required=True)
    command = sub.add_parser("register-project")
    command.add_argument("--workspace-dir", type=Path, required=True)
    command.add_argument("--project-dir", type=Path, required=True)
    command.add_argument("--project-id", required=True)
    command = sub.add_parser("register-agent")
    command.add_argument("--workspace-dir", type=Path, required=True)
    command.add_argument("--agent-json", type=Path, required=True)
    command = sub.add_parser("bind-adapter")
    command.add_argument("--workspace-dir", type=Path, required=True)
    command.add_argument("--agent-id", required=True)
    command.add_argument("--adapter-executable", required=True)
    command = sub.add_parser("approve")
    command.add_argument("--workspace-dir", type=Path, required=True)
    command.add_argument("--assignment-id", required=True)
    command.add_argument("--approver", required=True)
    command.add_argument("--agent-id")
    command.add_argument("--confirm", required=True)
    command = sub.add_parser("dispatch", help="Dispatch one approved assignment; dry-run unless --execute is provided")
    command.add_argument("--workspace-dir", type=Path, required=True)
    command.add_argument("--assignment-id", required=True)
    command.add_argument("--agent-id")
    command.add_argument("--execute", action="store_true")
    command.add_argument("--confirm")
    command.add_argument("--claim-token")
    args = parser.parse_args()
    try:
        if args.command == "init":
            print(init(args.workspace_dir))
        elif args.command == "register-project":
            add_project(args.workspace_dir, args.project_dir, args.project_id)
            print("Project registered")
        elif args.command == "register-agent":
            add_agent(args.workspace_dir, read(args.agent_json, {}))
            print("Agent registered")
        elif args.command == "plan":
            result, path = plan(args.workspace_dir)
            print(f'{len(result["assignments"])} assignments: {path}')
        elif args.command == "bind-adapter":
            bind_adapter(args.workspace_dir, args.agent_id, args.adapter_executable)
            print("Adapter bound to Agent profile")
        elif args.command == "approve":
            result = approve(args.workspace_dir, args.assignment_id, args.approver, args.confirm, args.agent_id)
            print(json.dumps(result, ensure_ascii=False, indent=2))
        elif args.command == "dispatch":
            result = dispatch_assignment(args.workspace_dir, args.assignment_id, args.agent_id, args.execute, args.confirm, args.claim_token)
            print(json.dumps(result, ensure_ascii=False, indent=2))
            if result.get("mode") == "executed" and result.get("status") != "succeeded":
                return 1
        else:
            result = portfolio(args.workspace_dir)
            output = factory_dir(args.workspace_dir)
            write(output / "portfolio-report.json", result)
            if args.command == "dashboard":
                (output / "index.html").write_text(page(result), encoding="utf-8")
            print(output / ("index.html" if args.command == "dashboard" else "portfolio-report.json"))
        return 0
    except (OSError, ValueError, RuntimeError, TypeError) as exc:
        print(f"TASDS factory: ERROR — {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
