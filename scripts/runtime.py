#!/usr/bin/env python3
"""Controlled TASDS Agent runtime. TASK commands are never executed by this script."""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
import re
import subprocess
import sys
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path

from engine import audit_evidence, build_plan, load_tasks, path_violations

VERSION = "1.0"
SHA_RE = re.compile(r"^[0-9a-fA-F]{7,40}$")
ENV_RE = re.compile(r"^[A-Z_][A-Z0-9_]*$")
DEFAULT_ENV = ["PATH", "HOME", "TMPDIR", "TEMP", "TMP", "SYSTEMROOT", "WINDIR"]
MAX_OUTPUT = 1_000_000


def now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def paths(root):
    base = root / ".tasds"
    runtime = base / "runtime"
    return {
        "config": runtime / "runtime.json",
        "state": runtime / "state.json",
        "manifest": runtime / "dispatch-manifest.json",
        "lock": runtime / "runtime.lock",
        "logs": runtime / "logs",
        "events": runtime / "events.jsonl",
        "evidence": base / "evidence",
    }


def read_json(path):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ValueError(f"Cannot read JSON {path}: {exc}") from exc


def write_json(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_suffix(path.suffix + ".tmp")
    temp.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    os.replace(temp, path)


def emit_event(root, event_type, task_id=None, **fields):
    """Append privacy-minimized events; never persist prompts, stdout, env, or secrets."""
    allowed = {
        "status", "branch", "base_commit", "commit_sha", "changed_files_count",
        "task_count", "duration_seconds", "g4_status", "g5_status", "failure_type", "telemetry", "attempt",
    }
    event = {"event_id": str(uuid.uuid4()), "timestamp": now(), "event_type": event_type}
    if task_id:
        event["task_id"] = task_id
    for key, value in fields.items():
        if key in allowed and value is not None:
            event[key] = value
    target = paths(root)["events"]
    target.parent.mkdir(parents=True, exist_ok=True)
    with target.open("a", encoding="utf-8") as stream:
        stream.write(json.dumps(event, ensure_ascii=False, allow_nan=False) + "\n")
        stream.flush()
        os.fsync(stream.fileno())
    return event


def validate_telemetry(value):
    if value is None:
        return None
    if not isinstance(value, dict):
        raise ValueError("Adapter telemetry must be a JSON object")
    allowed = {"provider", "model", "prompt_tokens", "completion_tokens", "total_tokens", "cost_usd", "duration_ms"}
    if set(value) - allowed:
        raise ValueError("Adapter telemetry contains unsupported fields")
    result = {}
    for key in ("provider", "model"):
        if key in value:
            item = value[key]
            if not isinstance(item, str) or not item.strip() or len(item) > 100:
                raise ValueError(f"telemetry.{key} must be a non-empty string up to 100 chars")
            result[key] = item.strip()
    for key in ("prompt_tokens", "completion_tokens", "total_tokens"):
        if key in value:
            item = value[key]
            if not isinstance(item, int) or isinstance(item, bool) or item < 0:
                raise ValueError(f"telemetry.{key} must be a non-negative integer")
            result[key] = item
    if "prompt_tokens" in result and "completion_tokens" in result:
        expected = result["prompt_tokens"] + result["completion_tokens"]
        if "total_tokens" in result and result["total_tokens"] != expected:
            raise ValueError("telemetry.total_tokens must equal prompt_tokens + completion_tokens")
        result.setdefault("total_tokens", expected)
    for key in ("cost_usd", "duration_ms"):
        if key in value:
            item = value[key]
            if isinstance(item, bool) or not isinstance(item, (int, float)) or not math.isfinite(item) or item < 0:
                raise ValueError(f"telemetry.{key} must be a finite non-negative number")
            result[key] = float(item)
    return result


def default_config():
    return {
        "schema_version": VERSION,
        "execution": {
            "enabled": False,
            "adapter": {"executable": "", "args": []},
            "timeout_seconds": 1800,
            "env_allowlist": DEFAULT_ENV,
        },
        "git": {"base_ref": "HEAD", "branch_prefix": "tasds/"},
    }


def init(root):
    cfg = paths(root)["config"]
    if cfg.exists():
        raise ValueError(f"Config already exists; refusing to overwrite: {cfg}")
    write_json(cfg, default_config())
    emit_event(root, "runtime.initialized", status="disabled_by_default")
    return cfg


def config(root):
    cfg = read_json(paths(root)["config"])
    if not isinstance(cfg, dict) or cfg.get("schema_version") != VERSION:
        raise ValueError("runtime.json schema_version must be 1.0")
    ex, gc = cfg.get("execution"), cfg.get("git")
    if not isinstance(ex, dict) or not isinstance(gc, dict):
        raise ValueError("runtime.json requires execution and git objects")
    if not isinstance(ex.get("enabled"), bool):
        raise ValueError("execution.enabled must be boolean")
    adapter = ex.get("adapter")
    if not isinstance(adapter, dict) or not isinstance(adapter.get("executable", ""), str):
        raise ValueError("execution.adapter.executable must be a string")
    if not isinstance(adapter.get("args", []), list) or not all(isinstance(x, str) for x in adapter.get("args", [])):
        raise ValueError("execution.adapter.args must be a string array")
    timeout = ex.get("timeout_seconds", 1800)
    if not isinstance(timeout, int) or isinstance(timeout, bool) or not 1 <= timeout <= 86400:
        raise ValueError("timeout_seconds must be between 1 and 86400")
    envs = ex.get("env_allowlist", DEFAULT_ENV)
    if not isinstance(envs, list) or not all(isinstance(x, str) and ENV_RE.fullmatch(x) for x in envs):
        raise ValueError("env_allowlist contains an invalid environment variable name")
    base = gc.get("base_ref", "HEAD")
    prefix = gc.get("branch_prefix", "tasds/")
    if not isinstance(base, str) or not re.fullmatch(r"[A-Za-z0-9_./-]+", base) or base.startswith("-"):
        raise ValueError("git.base_ref contains unsupported characters")
    if not isinstance(prefix, str) or not re.fullmatch(r"[A-Za-z0-9._/-]+", prefix) or ".." in prefix or "//" in prefix:
        raise ValueError("git.branch_prefix is unsafe")
    return cfg


def git(cwd, *args, check=True):
    try:
        result = subprocess.run(
            ["git", *args], cwd=str(cwd), text=True,
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=False,
        )
    except OSError as exc:
        raise RuntimeError(f"Cannot start Git: {exc}") from exc
    if check and result.returncode:
        raise RuntimeError(f"Git {args[0]} failed: {(result.stderr or result.stdout).strip()}")
    return result


def repo_root(root):
    top = Path(git(root, "rev-parse", "--show-toplevel").stdout.strip()).resolve()
    if top != root.resolve():
        raise ValueError("--project-dir must be the Git repository root")
    return top


def commit(root, ref):
    sha = git(root, "rev-parse", "--verify", "--end-of-options", f"{ref}^{{commit}}").stdout.strip()
    if not SHA_RE.fullmatch(sha):
        raise ValueError(f"Cannot resolve commit ref: {ref}")
    return sha


def workspace(root, task_id, attempt=1):
    suffix = "" if attempt <= 1 else f"-retry-{attempt}"
    return root.parent / f".{root.name}-tasds-workspaces" / f"{task_id}{suffix}"


def acquire_lock(root):
    path = paths(root)["lock"]
    path.parent.mkdir(parents=True, exist_ok=True)
    try:
        with path.open("x", encoding="utf-8") as stream:
            json.dump({"pid": os.getpid(), "created_at": now()}, stream)
    except FileExistsError as exc:
        raise RuntimeError(f"Runtime is locked: {path}; inspect and remove stale lock manually") from exc
    return path


def task_hash(task):
    payload = json.dumps(task, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()
    return hashlib.sha256(payload).hexdigest()


def state_for(root, tasks):
    state_path = paths(root)["state"]
    state = read_json(state_path) if state_path.exists() else {
        "schema_version": VERSION, "created_at": now(), "tasks": {},
    }
    if not isinstance(state, dict) or not isinstance(state.get("tasks"), dict):
        raise ValueError("Runtime state is malformed")
    for task in tasks:
        tid, digest = task["task_id"], task_hash(task)
        prior = state["tasks"].get(tid)
        if prior is None:
            state["tasks"][tid] = {"status": "pending", "attempts": 0, "task_sha256": digest}
        elif not isinstance(prior, dict):
            raise ValueError(f"Runtime state for {tid} must be an object")
        elif prior.get("task_sha256") and prior["task_sha256"] != digest:
            evidence = paths(root)["evidence"] / f"{tid}.json"
            if evidence.is_file():
                archive = paths(root)["logs"] / (
                    f"{tid}-evidence-{datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ')}.json"
                )
                archive.parent.mkdir(parents=True, exist_ok=True)
                os.replace(evidence, archive)
            state["tasks"][tid] = {
                "status": "pending", "attempts": int(prior.get("attempts", 0)),
                "task_sha256": digest, "invalidated_at": now(),
                "previous_commit_sha": prior.get("commit_sha"),
                "reason": "TASK contract changed; previous evidence archived",
            }
        else:
            prior["task_sha256"] = digest
            prior.setdefault("status", "pending")
            prior.setdefault("attempts", 0)
    state["updated_at"] = now()
    return state


def prepare(root):
    lock_path = acquire_lock(root)
    try:
        repo_root(root)
        cfg, tasks = config(root), load_tasks(root)
        plan, state = build_plan(tasks), state_for(root, tasks)
        by_id = {task["task_id"]: task for task in tasks}
        entries = []
        for item in plan["execution_order"]:
            tid, task = item["task_id"], by_id[item["task_id"]]
            entries.append({
                "sequence": item["sequence"], "wave": item["wave"], "task_id": tid,
                "task_sha256": task_hash(task), "title": item["title"], "owner_role": item["owner_role"],
                "depends_on": item["depends_on"],
                "branch": cfg["git"].get("branch_prefix", "tasds/") + tid,
                "workspace": str(workspace(root, tid)),
                "allowed_paths": task["allowed_paths"],
                "forbidden_paths": task.get("forbidden_paths", []),
                "required_tests": item["required_tests"],
            })
        manifest = {
            "protocol_version": VERSION, "generated_at": now(), "project_root": str(root),
            "base_ref": cfg["git"].get("base_ref", "HEAD"),
            "execution_mode": "serial dispatch; isolated Git worktrees",
            "task_count": len(entries), "parallel_waves": plan["parallel_waves"], "tasks": entries,
            "notes": [
                "Prepare does not start an Agent or run test commands.",
                "Each dispatch requires explicit owner approval for the specific TASK.",
                "Dependency commits must be integrated into base_ref before a dependent TASK is dispatched.",
                "A Git worktree is not an operating-system security sandbox.",
            ],
        }
        write_json(paths(root)["state"], state)
        write_json(paths(root)["manifest"], manifest)
        emit_event(root, "runtime.prepared", status="ready", task_count=len(entries))
        return manifest
    finally:
        lock_path.unlink(missing_ok=True)


def check_primary_tree(root):
    lines = git(root, "status", "--porcelain=v1", "--untracked-files=all").stdout.splitlines()
    unsafe = []
    for line in lines:
        if not line:
            continue
        if line.startswith("?? ") and line[3:].startswith(".tasds/"):
            continue
        unsafe.append(line)
    if unsafe:
        raise ValueError("Primary worktree contains uncommitted source changes; commit/stash first:\n- " + "\n- ".join(unsafe))


def adapter_response(raw, task_id):
    if len(raw.encode("utf-8")) > MAX_OUTPUT:
        raise ValueError("Adapter stdout exceeds 1 MB")
    try:
        data = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise ValueError("Adapter stdout must contain one JSON object") from exc
    if (
        not isinstance(data, dict) or data.get("protocol_version") != VERSION
        or data.get("task_id") != task_id or data.get("status") != "succeeded"
        or not isinstance(data.get("review"), dict)
        or not isinstance(data.get("test_runs"), list)
        or not isinstance(data.get("acceptance"), list)
    ):
        raise ValueError("Adapter response does not match Agent Adapter Protocol 1.0")
    telemetry = validate_telemetry(data.get("telemetry"))
    if telemetry is not None:
        data["telemetry"] = telemetry
    return data


def invoke(root, worktree, task, base_sha, cfg):
    execution = cfg["execution"]
    adapter = execution["adapter"]
    executable = Path(adapter["executable"]).expanduser()
    if not executable.is_absolute() or not executable.is_file() or not os.access(executable, os.X_OK):
        raise ValueError("adapter.executable must be an existing executable absolute path")
    request = {
        "protocol_version": VERSION, "task": task, "project_root": str(root),
        "workspace": str(worktree), "base_commit": base_sha,
        "instructions": [
            "Work only inside the assigned workspace and follow TASK path constraints.",
            "Run required tests and provide actual execution records.",
            "Commit changes on the current branch; do not merge or deploy.",
            "Provide independent review evidence; never fabricate test or acceptance evidence.",
        ],
    }
    allowed = set(execution.get("env_allowlist", DEFAULT_ENV))
    env = {key: value for key, value in os.environ.items() if key in allowed}
    try:
        result = subprocess.run(
            [str(executable), *adapter.get("args", [])], cwd=str(worktree),
            input=json.dumps(request, ensure_ascii=False), text=True,
            stdout=subprocess.PIPE, stderr=subprocess.PIPE,
            timeout=execution.get("timeout_seconds", 1800), env=env,
            shell=False, check=False,
        )
    except subprocess.TimeoutExpired as exc:
        raise RuntimeError("Agent adapter timed out") from exc
    except OSError as exc:
        raise RuntimeError(f"Cannot start Agent adapter: {exc}") from exc
    logdir = paths(root)["logs"]
    logdir.mkdir(parents=True, exist_ok=True)
    (logdir / f"{task['task_id']}.stderr.log").write_text(result.stderr[-200_000:], encoding="utf-8")
    if result.returncode:
        raise RuntimeError(f"Adapter exited {result.returncode}; see .tasds/runtime/logs/{task['task_id']}.stderr.log")
    return adapter_response(result.stdout, task["task_id"])


def dispatch(root, task_id, execute=False, confirm=None):
    lock_path = acquire_lock(root)
    try:
        repo_root(root)
        cfg, tasks = config(root), load_tasks(root)
        by_id = {task["task_id"]: task for task in tasks}
        if task_id not in by_id:
            raise ValueError(f"Unknown TASK: {task_id}")
        task, pp = by_id[task_id], paths(root)
        if not pp["state"].is_file() or not pp["manifest"].is_file():
            raise ValueError("Run runtime.py prepare first")
        state, manifest = read_json(pp["state"]), read_json(pp["manifest"])
        task_state = state.get("tasks", {}).get(task_id, {})
        item = next((x for x in manifest.get("tasks", []) if x.get("task_id") == task_id), None)
        if not item:
            raise ValueError("TASK missing from manifest; run prepare again")
        base_branch = cfg["git"].get("branch_prefix", "tasds/") + task_id
        prepared_worktree = str(workspace(root, task_id))
        if (
            item.get("branch") != base_branch or item.get("workspace") != prepared_worktree
            or item.get("task_sha256") != task_hash(task)
            or manifest.get("base_ref") != cfg["git"].get("base_ref", "HEAD")
        ):
            raise ValueError("TASK/config changed; run runtime.py prepare again")
        attempt_number = int(task_state.get("attempts", 0)) + 1
        expected_branch = base_branch if attempt_number == 1 else f"{base_branch}-retry-{attempt_number}"
        expected_worktree = str(workspace(root, task_id, attempt_number))
        if task_state.get("status") == "succeeded":
            raise ValueError("TASK already succeeded; refusing duplicate dispatch")
        if not execute:
            emit_event(root, "task.dry_run", task_id, status="dry_run", branch=expected_branch)
            return {
                "mode": "dry_run", "task_id": task_id, "branch": expected_branch,
                "workspace": expected_worktree, "confirm_required": f"RUN {task_id}",
            }
        if confirm != f"RUN {task_id}":
            raise ValueError(f"Exact confirmation required: --confirm 'RUN {task_id}'")
        if not cfg["execution"].get("enabled"):
            raise ValueError("execution.enabled=false; owner must explicitly enable execution")
        check_primary_tree(root)
        for dep in task.get("depends_on", []):
            dep_state = state.get("tasks", {}).get(dep, {})
            if dep_state.get("status") != "succeeded" or not dep_state.get("commit_sha"):
                raise ValueError(f"Dependency {dep} has not passed G4/G5")
        base_ref = cfg["git"].get("base_ref", "HEAD")
        base_sha = commit(root, base_ref)
        for dep in task.get("depends_on", []):
            dep_sha = state["tasks"][dep]["commit_sha"]
            if git(root, "merge-base", "--is-ancestor", dep_sha, base_sha, check=False).returncode:
                raise ValueError(f"Integrate dependency {dep} into {base_ref} before dispatching {task_id}")

        workspace_root = root.parent / f".{root.name}-tasds-workspaces"
        if workspace_root.is_symlink():
            raise ValueError("Worktree root cannot be a symlink")
        worktree = Path(expected_worktree).resolve()
        if workspace_root.resolve() not in worktree.parents or worktree.exists() or worktree.is_symlink():
            raise ValueError(f"Unsafe or existing worktree path; refusing overwrite: {worktree}")
        worktree.parent.mkdir(parents=True, exist_ok=True)
        branch = expected_branch
        git(root, "check-ref-format", "--branch", branch)
        if git(root, "show-ref", "--verify", "--quiet", f"refs/heads/{branch}", check=False).returncode == 0:
            raise ValueError(f"Branch already exists; refusing overwrite: {branch}")
        git(root, "worktree", "add", "-b", branch, str(worktree), base_sha)
        started_monotonic = time.monotonic()
        previous_evidence = pp["evidence"] / f"{task_id}.json"
        if attempt_number > 1 and previous_evidence.is_file():
            archive = pp["logs"] / f"{task_id}-attempt-{attempt_number - 1}-evidence.json"
            archive.parent.mkdir(parents=True, exist_ok=True)
            os.replace(previous_evidence, archive)
        for stale_key in ("error", "failed_at", "finished_at"):
            task_state.pop(stale_key, None)
        task_state.update({
            "status": "running", "attempts": attempt_number, "attempt": attempt_number,
            "branch": branch, "workspace": str(worktree), "base_commit": base_sha, "started_at": now(),
        })
        write_json(pp["state"], state)
        emit_event(root, "task.started", task_id, status="running", branch=branch, base_commit=base_sha, attempt=attempt_number)
        try:
            response = invoke(root, worktree, task, base_sha, cfg)
            actual_branch = git(worktree, "branch", "--show-current").stdout.strip()
            sha = git(worktree, "rev-parse", "HEAD").stdout.strip()
            if actual_branch != branch or not SHA_RE.fullmatch(sha):
                raise ValueError("Agent branch/commit does not match runtime expectation")
            if git(worktree, "merge-base", "--is-ancestor", base_sha, sha, check=False).returncode:
                raise ValueError("Agent commit is not based on the approved base commit")
            dirty = git(worktree, "status", "--porcelain=v1", "--untracked-files=all").stdout.strip()
            if dirty:
                raise ValueError("Agent worktree is not clean; commit or remove changes:\n" + dirty)
            changed = git(worktree, "diff", "--name-only", f"{base_sha}..{sha}").stdout.splitlines()
            if not changed:
                raise ValueError("Agent produced no committed file changes")
            violations = path_violations(task, changed)
            if violations:
                raise ValueError("Changed files violate TASK path scope:\n- " + "\n- ".join(violations))
            evidence = {
                "task_id": task_id, "branch": actual_branch, "commit_sha": sha,
                "changed_files": changed, "review": response["review"],
                "test_runs": response["test_runs"], "acceptance": response["acceptance"],
                "adapter_protocol": VERSION, "adapter_summary": response.get("summary", ""),
                "workspace": str(worktree), "base_commit": base_sha,
            }
            if response.get("telemetry") is not None:
                evidence["telemetry"] = response["telemetry"]
            evidence_file = pp["evidence"] / f"{task_id}.json"
            write_json(evidence_file, evidence)
            report = audit_evidence(root, tasks)
            row = next(x for x in report["tasks"] if x["task_id"] == task_id)
            passed = row["G4"]["status"] == "PASS" and row["G5"]["status"] == "PASS"
            task_state.update({
                "status": "succeeded" if passed else "blocked", "commit_sha": sha,
                "changed_files": changed, "evidence_file": str(evidence_file),
                "G4": row["G4"], "G5": row["G5"], "finished_at": now(),
            })
            state["updated_at"] = now()
            write_json(pp["state"], state)
            elapsed = round(time.monotonic() - started_monotonic, 3)
            emit_event(
                root, "task.completed", task_id, status=task_state["status"], branch=branch,
                commit_sha=sha, changed_files_count=len(changed), duration_seconds=elapsed,
                g4_status=row["G4"]["status"], g5_status=row["G5"]["status"],
                telemetry=response.get("telemetry"), attempt=attempt_number,
            )
            return {
                "mode": "executed", "task_id": task_id, "status": task_state["status"],
                "branch": branch, "commit_sha": sha, "changed_files": changed,
                "G4": row["G4"]["status"], "G5": row["G5"]["status"],
                "evidence_file": str(evidence_file), "workspace": str(worktree),
            }
        except Exception as exc:
            task_state.update({"status": "failed", "error": str(exc), "failed_at": now()})
            state["updated_at"] = now()
            write_json(pp["state"], state)
            emit_event(
                root, "task.failed", task_id, status="failed",
                duration_seconds=round(time.monotonic() - started_monotonic, 3),
                failure_type=type(exc).__name__,
            )
            raise
    finally:
        lock_path.unlink(missing_ok=True)


def status(root):
    state_file = paths(root)["state"]
    if not state_file.is_file():
        raise ValueError("Runtime state not found; run runtime.py prepare first")
    return read_json(state_file)


def main():
    parser = argparse.ArgumentParser(description="TASDS controlled Agent runtime")
    sub = parser.add_subparsers(dest="command", required=True)
    for name in ("init", "prepare", "status"):
        command = sub.add_parser(name)
        command.add_argument("--project-dir", type=Path, default=Path.cwd())
    command = sub.add_parser("dispatch", help="Dry-run by default; actual execution requires explicit approval")
    command.add_argument("--project-dir", type=Path, default=Path.cwd())
    command.add_argument("--task-id", required=True)
    command.add_argument("--execute", action="store_true")
    command.add_argument("--confirm")
    args = parser.parse_args()
    root = args.project_dir.expanduser().resolve()
    try:
        if args.command == "init":
            print(f"Created config: {init(root)}")
            print("Configure a trusted adapter; execution is disabled by default.")
        elif args.command == "prepare":
            manifest = prepare(root)
            print(f"Runtime prepared: {manifest['task_count']} tasks")
            print(paths(root)["manifest"])
        elif args.command == "status":
            current = status(root)
            for tid, item in sorted(current["tasks"].items()):
                print(f"{tid}: {item.get('status', 'unknown')}")
        else:
            result = dispatch(root, args.task_id, args.execute, args.confirm)
            print(json.dumps(result, ensure_ascii=False, indent=2))
            if result["mode"] == "executed" and result["status"] != "succeeded":
                return 1
        return 0
    except (OSError, ValueError, RuntimeError) as exc:
        print(f"TASDS runtime error: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
