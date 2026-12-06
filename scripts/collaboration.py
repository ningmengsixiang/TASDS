#!/usr/bin/env python3
"""TASDS multi-Agent collaboration: teams, leases, resource locks, reviews and retries."""
from __future__ import annotations

import argparse
import hashlib
import html
import json
import secrets
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

VERSION = "1.0"


def now():
    return datetime.now(timezone.utc)


def stamp(value=None):
    return (value or now()).isoformat(timespec="seconds")


def parse_time(value):
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00"))
    except (AttributeError, TypeError, ValueError) as exc:
        raise ValueError(f"Invalid timestamp: {value}") from exc


def base_dir(workspace):
    return workspace.expanduser().resolve() / ".tasds-factory"


def read(path, default=None):
    if not path.is_file():
        return default
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ValueError(f"Cannot read {path}: {exc}") from exc


def write(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_suffix(path.suffix + ".tmp")
    temp.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    temp.replace(path)


def config_path(workspace):
    return base_dir(workspace) / "collaboration.json"


def events_path(workspace):
    return base_dir(workspace) / "collaboration-events.jsonl"


def registry_path(workspace):
    return base_dir(workspace) / "factory.json"


def assignment_path(workspace):
    return base_dir(workspace) / "assignment-plan.json"


def init(workspace):
    path = config_path(workspace)
    if path.exists():
        raise ValueError(f"Collaboration config already exists: {path}")
    write(path, {
        "schema_version": VERSION,
        "created_at": stamp(),
        "policy": {
            "require_claim_for_dispatch": True,
            "default_lease_seconds": 900,
            "max_lease_seconds": 3600,
            "required_review_roles": ["qa"],
            "security_review_for_sensitive_tasks": True,
            "max_attempts": 3,
            "automatic_retry": False,
        },
        "teams": [],
        "claims": {},
        "reviews": {},
        "handoffs": {},
        "attempts": {},
    })
    return path


def load(workspace):
    data = read(config_path(workspace))
    if not isinstance(data, dict) or data.get("schema_version") != VERSION:
        raise ValueError("Collaboration config missing or unsupported; run collaboration.py init")
    data.setdefault("teams", [])
    data.setdefault("claims", {})
    data.setdefault("reviews", {})
    data.setdefault("handoffs", {})
    data.setdefault("attempts", {})
    policy = data.setdefault("policy", {})
    if policy.get("automatic_retry", False) is not False:
        raise ValueError("Automatic retry must remain disabled")
    return data


def registry(workspace):
    data = read(registry_path(workspace))
    if not isinstance(data, dict):
        raise ValueError("Factory registry not initialized")
    return data


def agents_by_id(workspace):
    return {agent["agent_id"]: agent for agent in registry(workspace).get("agents", [])}


def assignment(workspace, assignment_id):
    plan = read(assignment_path(workspace))
    if not isinstance(plan, dict):
        raise ValueError("Assignment plan missing; run factory.py plan")
    item = next((row for row in plan.get("assignments", []) if row.get("assignment_id") == assignment_id), None)
    if not item:
        raise ValueError(f"Unknown assignment: {assignment_id}")
    return plan, item


def task_fingerprint(task):
    payload = json.dumps(task, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()
    return hashlib.sha256(payload).hexdigest()


def ensure_current_contract(row, task):
    if row.get("task_sha256") != task_fingerprint(task):
        raise ValueError("TASK contract changed; regenerate the factory plan and obtain fresh approval")


def project_task(workspace, assignment_id):
    plan, row = assignment(workspace, assignment_id)
    projects = {p["project_id"]: p for p in registry(workspace).get("projects", [])}
    project = projects.get(row["project_id"])
    if not project:
        raise ValueError("Assignment project no longer registered")
    task_path = Path(project["path"]) / ".tasds" / "tasks" / f'{row["task_id"]}.json'
    task = read(task_path)
    if not isinstance(task, dict):
        raise ValueError(f"TASK contract not found: {task_path}")
    return plan, row, project, task


def append_event(workspace, event, **fields):
    data = {"timestamp": stamp(), "event": event, **fields}
    path = events_path(workspace)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as stream:
        stream.write(json.dumps(data, ensure_ascii=False) + "\n")
        stream.flush()
    return data


def acquire_state_lock(workspace):
    path = base_dir(workspace) / "collaboration.lock"
    path.parent.mkdir(parents=True, exist_ok=True)
    try:
        stream = path.open("x", encoding="utf-8")
        stream.write(json.dumps({"pid": __import__("os").getpid(), "created_at": stamp()}))
        stream.close()
    except FileExistsError as exc:
        raise RuntimeError(f"Collaboration state is locked: {path}; inspect stale lock before removal") from exc
    return path


def role_matches(agent, role):
    return agent.get("role") == role


def scope_root(pattern):
    pattern = str(pattern).replace("\\", "/").lstrip("./")
    if pattern in ("*", "**", ""):
        return ""
    wildcard = min([i for i in (pattern.find("*"), pattern.find("?"), pattern.find("[")) if i >= 0] or [len(pattern)])
    return pattern[:wildcard].rstrip("/")


def scopes_overlap(left, right):
    a, b = scope_root(left), scope_root(right)
    if not a or not b:
        return True
    return a == b or a.startswith(b + "/") or b.startswith(a + "/")


def claims_conflict(task, other_task, same_project=True):
    resources = set(task.get("shared_resources", []))
    other_resources = set(other_task.get("shared_resources", []))
    if resources.intersection(other_resources):
        return True, "shared_resources"
    if same_project:
        for left in task.get("allowed_paths", []):
            for right in other_task.get("allowed_paths", []):
                if scopes_overlap(left, right):
                    return True, f"path_scope:{left}:{right}"
    return False, None


def active_claims(data):
    current = now()
    expired = []
    active = {}
    for assignment_id, claim in data.get("claims", {}).items():
        if parse_time(claim["expires_at"]) <= current:
            expired.append(assignment_id)
        else:
            active[assignment_id] = claim
    return active, expired


def register_team(workspace, team):
    data = load(workspace)
    required = ("team_id", "name", "member_agent_ids")
    if not isinstance(team, dict) or any(key not in team for key in required):
        raise ValueError("Team requires team_id, name and member_agent_ids")
    if not isinstance(team["member_agent_ids"], list) or not team["member_agent_ids"]:
        raise ValueError("member_agent_ids must be a non-empty array")
    if len(set(team["member_agent_ids"])) != len(team["member_agent_ids"]):
        raise ValueError("Team member IDs must be unique")
    agents = agents_by_id(workspace)
    missing = [agent_id for agent_id in team["member_agent_ids"] if agent_id not in agents]
    if missing:
        raise ValueError("Unknown team members: " + ", ".join(missing))
    if any(item["team_id"] == team["team_id"] for item in data["teams"]):
        raise ValueError(f"Duplicate team_id: {team['team_id']}")
    coordinator = team.get("coordinator_agent_id")
    if coordinator and coordinator not in team["member_agent_ids"]:
        raise ValueError("coordinator_agent_id must be a team member")
    data["teams"].append({**team, "registered_at": stamp()})
    write(config_path(workspace), data)


def claim(workspace, assignment_id, agent_id, lease_seconds=None):
    lock = acquire_state_lock(workspace)
    token = secrets.token_urlsafe(32)
    try:
        data = load(workspace)
        plan, row, project, task = project_task(workspace, assignment_id)
        ensure_current_contract(row, task)
        if row.get("status") != "APPROVED":
            raise ValueError("Only APPROVED assignments can be claimed")
        plan_rows = {entry["task_id"]: entry for entry in plan.get("assignments", []) if entry.get("project_id") == project["project_id"]}
        for dependency in task.get("depends_on", []):
            dependency_row = plan_rows.get(dependency)
            if not dependency_row or dependency_row.get("status") != "SUCCEEDED":
                raise ValueError(f"Dependency {dependency} has not passed runtime and collaboration review")
        assigned_agent = row.get("assigned_agent_id")
        if assigned_agent != agent_id:
            raise ValueError("Only the approved Agent may claim this assignment")
        agents = agents_by_id(workspace)
        agent = agents.get(agent_id)
        if not agent or agent.get("status", "active") != "active" or not role_matches(agent, row.get("owner_role")):
            raise ValueError("Agent is inactive or does not match the TASK role")
        team_id = task.get("team_id")
        if team_id:
            team = next((t for t in data["teams"] if t["team_id"] == team_id), None)
            if not team or agent_id not in team["member_agent_ids"]:
                raise ValueError(f"Agent is not a member of required team {team_id}")
        policy = data["policy"]
        for field in ("allowed_paths", "shared_resources"):
            values = task.get(field, [])
            if not isinstance(values, list) or not all(isinstance(value, str) and value for value in values):
                raise ValueError(f"TASK {field} must be an array of non-empty strings")
        seconds = lease_seconds if lease_seconds is not None else policy.get("default_lease_seconds", 900)
        max_seconds = policy.get("max_lease_seconds", 3600)
        if not isinstance(seconds, int) or isinstance(seconds, bool) or not 60 <= seconds <= max_seconds:
            raise ValueError(f"lease_seconds must be between 60 and {max_seconds}")
        current_claims, expired = active_claims(data)
        for expired_id in expired:
            old = data["claims"].pop(expired_id)
            append_event(workspace, "claim.expired", assignment_id=expired_id, agent_id=old["agent_id"])
        if expired:
            write(config_path(workspace), data)
        if assignment_id in current_claims:
            raise ValueError("Assignment already has an active claim")
        current_agent_claims = [c for c in current_claims.values() if c["agent_id"] == agent_id]
        if len(current_agent_claims) >= agent["max_concurrency"]:
            raise ValueError("Agent has reached max_concurrency")
        for other_id, other_claim in current_claims.items():
            _, other_row, other_project, other_task = project_task(workspace, other_id)
            conflict, reason = claims_conflict(task, other_task, same_project=other_project["project_id"] == project["project_id"])
            if conflict:
                raise ValueError(f"Resource conflict with {other_id}: {reason}")
        expiry = now() + timedelta(seconds=seconds)
        record = {
            "agent_id": agent_id,
            "project_id": project["project_id"],
            "token_sha256": hashlib.sha256(token.encode()).hexdigest(),
            "acquired_at": stamp(),
            "heartbeat_at": stamp(),
            "expires_at": stamp(expiry),
            "lease_seconds": seconds,
            "task_sha256": row.get("task_sha256"),
            "shared_resources": task.get("shared_resources", []),
            "allowed_paths": task.get("allowed_paths", []),
        }
        data["claims"][assignment_id] = record
        write(config_path(workspace), data)
        append_event(workspace, "claim.acquired", assignment_id=assignment_id, agent_id=agent_id, expires_at=record["expires_at"])
        return {"assignment_id": assignment_id, "agent_id": agent_id, "lease_seconds": seconds, "expires_at": record["expires_at"], "claim_token": token}
    finally:
        lock.unlink(missing_ok=True)


def validate_dispatch_claim(workspace, assignment_id, agent_id, token):
    if not token:
        raise ValueError("An active collaboration claim token is required for real dispatch")
    data = load(workspace)
    record = data["claims"].get(assignment_id)
    if not record or record["agent_id"] != agent_id:
        raise ValueError("No active claim exists for this assignment/Agent")
    if parse_time(record["expires_at"]) <= now():
        raise ValueError("Collaboration claim lease expired; claim the assignment again")
    digest = hashlib.sha256(token.encode()).hexdigest()
    if not secrets.compare_digest(digest, record["token_sha256"]):
        raise ValueError("Invalid collaboration claim token")
    return True


def release_dispatch_claim(workspace, assignment_id, agent_id, token, outcome):
    lock = acquire_state_lock(workspace)
    try:
        data = load(workspace)
        record = data["claims"].get(assignment_id)
        if record and record["agent_id"] == agent_id:
            digest = hashlib.sha256((token or "").encode()).hexdigest()
            if secrets.compare_digest(digest, record["token_sha256"]):
                data["claims"].pop(assignment_id, None)
                write(config_path(workspace), data)
                append_event(workspace, "claim.released_after_dispatch", assignment_id=assignment_id, agent_id=agent_id, outcome=outcome)
    finally:
        lock.unlink(missing_ok=True)


def heartbeat(workspace, assignment_id, agent_id, token, lease_seconds=None):
    lock = acquire_state_lock(workspace)
    try:
        data = load(workspace)
        record = data["claims"].get(assignment_id)
        if not record or record["agent_id"] != agent_id:
            raise ValueError("Active claim not found")
        if parse_time(record["expires_at"]) <= now():
            raise ValueError("Claim expired; acquire a new claim")
        digest = hashlib.sha256(token.encode()).hexdigest()
        if not secrets.compare_digest(digest, record["token_sha256"]):
            raise ValueError("Invalid claim token")
        seconds = lease_seconds or record["lease_seconds"]
        maximum = data["policy"].get("max_lease_seconds", 3600)
        if not isinstance(seconds, int) or isinstance(seconds, bool) or not 60 <= seconds <= maximum:
            raise ValueError(f"lease_seconds must be between 60 and {maximum}")
        record["heartbeat_at"] = stamp()
        record["expires_at"] = stamp(now() + timedelta(seconds=seconds))
        record["lease_seconds"] = seconds
        write(config_path(workspace), data)
        append_event(workspace, "claim.heartbeat", assignment_id=assignment_id, agent_id=agent_id, expires_at=record["expires_at"])
        return {"assignment_id": assignment_id, "agent_id": agent_id, "expires_at": record["expires_at"]}
    finally:
        lock.unlink(missing_ok=True)


def release(workspace, assignment_id, agent_id, token, reason="agent_released"):
    lock = acquire_state_lock(workspace)
    try:
        data = load(workspace)
        record = data["claims"].get(assignment_id)
        if not record or record["agent_id"] != agent_id:
            raise ValueError("Active claim not found")
        digest = hashlib.sha256(token.encode()).hexdigest()
        if not secrets.compare_digest(digest, record["token_sha256"]):
            raise ValueError("Invalid claim token")
        data["claims"].pop(assignment_id)
        write(config_path(workspace), data)
        append_event(workspace, "claim.released", assignment_id=assignment_id, agent_id=agent_id, reason=reason)
        return True
    finally:
        lock.unlink(missing_ok=True)


def required_review_roles(data, task):
    roles = task.get("review_roles", data["policy"].get("required_review_roles", ["qa"]))
    if not isinstance(roles, list) or not all(isinstance(role, str) for role in roles):
        raise ValueError("TASK review_roles must be an array of role names")
    roles = list(dict.fromkeys(roles))
    if task.get("security_review_required") and data["policy"].get("security_review_for_sensitive_tasks", True) and "security" not in roles:
        roles.append("security")
    return roles


def review(workspace, assignment_id, reviewer_id, decision, evidence_uri, note=""):
    if decision not in ("approve", "reject"):
        raise ValueError("decision must be approve or reject")
    if not isinstance(evidence_uri, str) or not evidence_uri.strip():
        raise ValueError("A review evidence URI is required")
    data = load(workspace)
    plan, row, project, task = project_task(workspace, assignment_id)
    ensure_current_contract(row, task)
    if row.get("status") not in ("COLLAB_REVIEW", "BLOCKED_REVIEW"):
        raise ValueError("Assignment is not awaiting a collaboration review")
    agents = agents_by_id(workspace)
    reviewer = agents.get(reviewer_id)
    if not reviewer or reviewer.get("status", "active") != "active":
        raise ValueError("Reviewer Agent is missing or inactive")
    if reviewer_id == row.get("assigned_agent_id"):
        raise ValueError("Implementing Agent cannot approve its own work")
    required = required_review_roles(data, task)
    role = reviewer.get("role")
    if role not in required:
        raise ValueError(f"Reviewer role {role} is not required; expected: {required}")
    current = data["reviews"].setdefault(assignment_id, {})
    current[role] = {
        "reviewer_agent_id": reviewer_id,
        "decision": decision,
        "evidence_uri": evidence_uri.strip(),
        "note": note,
        "reviewed_at": stamp(),
    }
    write(config_path(workspace), data)
    row["collaboration_reviews"] = current
    if decision == "reject":
        row["status"] = "BLOCKED_REVIEW"
    elif all(current.get(required_role, {}).get("decision") == "approve" for required_role in required):
        row["status"] = "SUCCEEDED"
        row["completed_at"] = stamp()
    else:
        row["status"] = "COLLAB_REVIEW"
    write(assignment_path(workspace), plan)
    append_event(workspace, "review.recorded", assignment_id=assignment_id, reviewer_agent_id=reviewer_id, role=role, decision=decision, status=row["status"])
    return {"assignment_id": assignment_id, "reviewer_agent_id": reviewer_id, "role": role, "decision": decision, "required_roles": required, "status": row["status"]}


def handoff(workspace, assignment_id, from_agent_id, to_agent_id, summary, evidence_uri=""):
    if not summary.strip():
        raise ValueError("Handoff summary must be non-empty")
    data = load(workspace)
    _, row, _, task = project_task(workspace, assignment_id)
    ensure_current_contract(row, task)
    agents = agents_by_id(workspace)
    source, target = agents.get(from_agent_id), agents.get(to_agent_id)
    if not source or not target:
        raise ValueError("Both handoff Agents must be registered")
    if from_agent_id not in (row.get("assigned_agent_id"), row.get("handoff_agent_id")):
        raise ValueError("Only the assigned Agent or prior handoff recipient may create this handoff")
    item = {
        "from_agent_id": from_agent_id, "to_agent_id": to_agent_id,
        "from_role": source["role"], "to_role": target["role"],
        "summary": summary.strip(), "evidence_uri": evidence_uri.strip(),
        "created_at": stamp(),
    }
    data["handoffs"].setdefault(assignment_id, []).append(item)
    write(config_path(workspace), data)
    row["handoff_agent_id"] = to_agent_id
    plan = read(assignment_path(workspace))
    for entry in plan["assignments"]:
        if entry["assignment_id"] == assignment_id:
            entry["handoff_agent_id"] = to_agent_id
            entry.setdefault("handoffs", []).append(item)
    write(assignment_path(workspace), plan)
    append_event(workspace, "agent.handoff", assignment_id=assignment_id, from_agent_id=from_agent_id, to_agent_id=to_agent_id)
    return item


def retry(workspace, assignment_id, approver, note, confirm):
    if confirm != f"RETRY {assignment_id}":
        raise ValueError("Exact retry confirmation phrase required")
    if not approver.strip() or not note.strip():
        raise ValueError("Approver and recovery note are required")
    data = load(workspace)
    plan, row, project, task = project_task(workspace, assignment_id)
    ensure_current_contract(row, task)
    if row.get("status") not in ("FAILED", "BLOCKED_GATES", "BLOCKED_REVIEW"):
        raise ValueError("Only FAILED/BLOCKED assignments can be retried")
    attempts = int(data["attempts"].get(assignment_id, 1))
    maximum = int(data["policy"].get("max_attempts", 3))
    if attempts >= maximum:
        raise ValueError(f"Retry limit reached ({maximum}); require an approved exception outside the CLI")
    data["attempts"][assignment_id] = attempts + 1
    project_root = Path(project["path"])
    runtime_state_path = project_root / ".tasds" / "runtime" / "state.json"
    runtime_state = read(runtime_state_path, {"schema_version": "1.0", "tasks": {}})
    task_state = runtime_state.setdefault("tasks", {}).setdefault(row["task_id"], {"attempts": attempts})
    task_state.update({
        "status": "pending",
        "retry_approved_by": approver,
        "retry_approved_at": stamp(),
        "retry_note": note.strip(),
    })
    for key in ("commit_sha", "changed_files", "evidence_file", "G4", "G5", "error"):
        task_state.pop(key, None)
    runtime_state["updated_at"] = stamp()
    write(runtime_state_path, runtime_state)
    row.update({
        "status": "APPROVED",
        "retry_count": attempts,
        "retry_approved_by": approver,
        "retry_approved_at": stamp(),
        "retry_note": note.strip(),
    })
    row.pop("error", None)
    row.pop("runtime_result", None)
    row.pop("collaboration_reviews", None)
    data["reviews"].pop(assignment_id, None)
    write(config_path(workspace), data)
    write(assignment_path(workspace), plan)
    append_event(workspace, "assignment.retry_approved", assignment_id=assignment_id, approver=approver, retry_count=attempts + 1, note=note.strip())
    return {"assignment_id": assignment_id, "status": "APPROVED", "retry_count": attempts + 1, "note": note.strip()}


def board(workspace):
    data = load(workspace)
    plan = read(assignment_path(workspace), {"assignments": []})
    active, expired = active_claims(data)
    rows = []
    for item in plan.get("assignments", []):
        claim_info = active.get(item["assignment_id"])
        rows.append({
            "assignment_id": item["assignment_id"],
            "project_id": item.get("project_id"),
            "task_id": item.get("task_id"),
            "title": item.get("title"),
            "owner_role": item.get("owner_role"),
            "status": item.get("status"),
            "assigned_agent_id": item.get("assigned_agent_id"),
            "claim_agent_id": claim_info.get("agent_id") if claim_info else None,
            "claim_expires_at": claim_info.get("expires_at") if claim_info else None,
            "required_review_roles": item.get("required_review_roles", []),
            "reviewed_roles": sorted((item.get("collaboration_reviews") or {}).keys()),
            "handoff_count": len(item.get("handoffs", [])),
        })
    result = {
        "board_version": VERSION, "generated_at": stamp(),
        "team_count": len(data["teams"]), "active_claim_count": len(active),
        "expired_claim_count": len(expired), "assignments": rows,
        "teams": data["teams"],
    }
    write(base_dir(workspace) / "collaboration-board.json", result)
    return result


def render_board(result):
    rows = "".join(
        "<tr><td>" + html.escape(str(row.get("project_id") or "")) + "</td><td>"
        + html.escape(str(row.get("task_id") or "")) + "</td><td>"
        + html.escape(str(row.get("owner_role") or "")) + "</td><td>"
        + html.escape(str(row.get("status") or "")) + "</td><td>"
        + html.escape(str(row.get("assigned_agent_id") or "—")) + "</td><td>"
        + html.escape(str(row.get("claim_agent_id") or "—")) + "</td></tr>"
        for row in result["assignments"]
    )
    return (
        '<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width">'
        "<title>TASDS Collaboration Board</title><style>body{font:15px system-ui;margin:2rem;background:#f6f7f5;color:#252a25}"
        "main{max-width:1100px;margin:auto}table{border-collapse:collapse;width:100%;background:white}"
        "td,th{padding:.7rem;border-bottom:1px solid #ddd;text-align:left}th{background:#edf0eb}</style><main>"
        "<h1>TASDS Multi-Agent Collaboration Board</h1><p>" + str(result["team_count"]) + " teams · "
        + str(result["active_claim_count"]) + " active leases · " + str(result["expired_claim_count"])
        + " expired leases</p><table><thead><tr><th>Project</th><th>Task</th><th>Role</th><th>Status</th>"
        "<th>Assigned Agent</th><th>Claim</th></tr></thead><tbody>" + rows + "</tbody></table></main></html>"
    )


def main():
    parser = argparse.ArgumentParser(description="TASDS multi-Agent collaboration coordinator")
    sub = parser.add_subparsers(dest="command", required=True)
    for name in ("init", "board"):
        command = sub.add_parser(name)
        command.add_argument("--workspace-dir", type=Path, required=True)
    command = sub.add_parser("team-register")
    command.add_argument("--workspace-dir", type=Path, required=True)
    command.add_argument("--team-json", type=Path, required=True)
    command = sub.add_parser("claim")
    command.add_argument("--workspace-dir", type=Path, required=True)
    command.add_argument("--assignment-id", required=True)
    command.add_argument("--agent-id", required=True)
    command.add_argument("--lease-seconds", type=int)
    command = sub.add_parser("heartbeat")
    command.add_argument("--workspace-dir", type=Path, required=True)
    command.add_argument("--assignment-id", required=True)
    command.add_argument("--agent-id", required=True)
    command.add_argument("--claim-token", required=True)
    command.add_argument("--lease-seconds", type=int)
    for name in ("release",):
        command = sub.add_parser(name)
        command.add_argument("--workspace-dir", type=Path, required=True)
        command.add_argument("--assignment-id", required=True)
        command.add_argument("--agent-id", required=True)
        command.add_argument("--claim-token", required=True)
    command = sub.add_parser("review")
    command.add_argument("--workspace-dir", type=Path, required=True)
    command.add_argument("--assignment-id", required=True)
    command.add_argument("--reviewer-agent-id", required=True)
    command.add_argument("--decision", choices=("approve", "reject"), required=True)
    command.add_argument("--evidence-uri", required=True)
    command.add_argument("--note", default="")
    command = sub.add_parser("handoff")
    command.add_argument("--workspace-dir", type=Path, required=True)
    command.add_argument("--assignment-id", required=True)
    command.add_argument("--from-agent-id", required=True)
    command.add_argument("--to-agent-id", required=True)
    command.add_argument("--summary", required=True)
    command.add_argument("--evidence-uri", default="")
    command = sub.add_parser("retry")
    command.add_argument("--workspace-dir", type=Path, required=True)
    command.add_argument("--assignment-id", required=True)
    command.add_argument("--approver", required=True)
    command.add_argument("--note", required=True)
    command.add_argument("--confirm", required=True)
    args = parser.parse_args()
    try:
        if args.command == "init":
            print(init(args.workspace_dir))
        elif args.command == "team-register":
            register_team(args.workspace_dir, read(args.team_json, {}))
            print("Team registered")
        elif args.command == "claim":
            print(json.dumps(claim(args.workspace_dir, args.assignment_id, args.agent_id, args.lease_seconds), ensure_ascii=False, indent=2))
        elif args.command == "heartbeat":
            result = heartbeat(args.workspace_dir, args.assignment_id, args.agent_id, args.claim_token, args.lease_seconds)
            print(json.dumps(result, ensure_ascii=False, indent=2))
        elif args.command == "release":
            release(args.workspace_dir, args.assignment_id, args.agent_id, args.claim_token)
            print("Claim released")
        elif args.command == "review":
            result = review(args.workspace_dir, args.assignment_id, args.reviewer_agent_id, args.decision, args.evidence_uri, args.note)
            print(json.dumps(result, ensure_ascii=False, indent=2))
        elif args.command == "handoff":
            result = handoff(args.workspace_dir, args.assignment_id, args.from_agent_id, args.to_agent_id, args.summary, args.evidence_uri)
            print(json.dumps(result, ensure_ascii=False, indent=2))
        elif args.command == "retry":
            result = retry(args.workspace_dir, args.assignment_id, args.approver, args.note, args.confirm)
            print(json.dumps(result, ensure_ascii=False, indent=2))
        else:
            result = board(args.workspace_dir)
            output = base_dir(args.workspace_dir) / "collaboration-board.html"
            output.write_text(render_board(result), encoding="utf-8")
            print(base_dir(args.workspace_dir) / "collaboration-board.json")
            print(output)
        return 0
    except (OSError, ValueError, RuntimeError, TypeError) as exc:
        print(f"TASDS collaboration: ERROR — {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
