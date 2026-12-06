# TASDS 1.9 Factory Collaboration — Operations Quickstart

This guide describes an example local workspace. Replace paths, identities and adapter locations with reviewed production values.

## 0. Upgrade an existing 1.8 factory workspace

A factory workspace created before 1.9 may have `factory.json` but no collaboration state. Initialize collaboration once before running the 1.9 Planner or claim commands:

~~~bash
python3 scripts/collaboration.py init --workspace-dir ./factory-workspace
~~~

Register at least one QA Agent before dispatching tasks that use the default independent QA review policy. New workspaces created by 1.9 `factory.py init` already have collaboration state.

## 1. Bootstrap the factory

~~~bash
python3 scripts/factory.py init --workspace-dir ./factory-workspace
python3 scripts/factory.py register-project --workspace-dir ./factory-workspace --project-dir ../project-a --project-id PROJECT-A
~~~

Register backend, QA and security profiles from `examples/factory-workspace/`. Profiles contain metadata only; never add keys or tokens.

~~~bash
python3 scripts/factory.py register-agent --workspace-dir ./factory-workspace --agent-json examples/factory-workspace/agent-backend.example.json
python3 scripts/factory.py register-agent --workspace-dir ./factory-workspace --agent-json examples/factory-workspace/agent-qa.example.json
python3 scripts/factory.py register-agent --workspace-dir ./factory-workspace --agent-json examples/factory-workspace/agent-security.example.json
python3 scripts/collaboration.py team-register --workspace-dir ./factory-workspace --team-json examples/factory-workspace/team-platform.example.json
~~~

## 2. Prepare the project Runtime

~~~bash
python3 scripts/runtime.py init --project-dir ../project-a
python3 scripts/factory.py bind-adapter --workspace-dir ./factory-workspace --agent-id backend-01 --adapter-executable /absolute/path/to/reviewed-adapter
~~~

Configure `../project-a/.tasds/runtime/runtime.json`: set `execution.enabled=true` only after owner review; set its Adapter executable to the same path; keep a minimal environment allowlist; set reviewed non-secret adapter args. Then:

~~~bash
python3 scripts/runtime.py prepare --project-dir ../project-a
~~~

## 3. Add collaboration metadata to TASK contracts

~~~json
{
  "team_id": "platform-delivery",
  "shared_resources": ["db:schema", "api:public-contract"],
  "review_roles": ["qa"],
  "security_review_required": true
}
~~~

Do not use shared resource strings as substitutes for allowed_paths. Both are required: path scopes protect source modifications; resource keys protect conceptual shared systems such as schemas and public APIs.

## 4. Plan and approve

~~~bash
python3 scripts/factory.py plan --workspace-dir ./factory-workspace
python3 scripts/factory.py approve --workspace-dir ./factory-workspace --assignment-id PROJECT-A:TASK-001 --agent-id backend-01 --approver owner --confirm "APPROVE PROJECT-A:TASK-001"
~~~

The approval binds the assignment to one registered Agent; it does not launch it.

## 5. Claim, dry-run and dispatch

~~~bash
python3 scripts/collaboration.py claim --workspace-dir ./factory-workspace --assignment-id PROJECT-A:TASK-001 --agent-id backend-01 --lease-seconds 900
~~~

The JSON result contains a one-time `claim_token`. Store it in a protected shell/session variable; do not paste it into a repository file or public channel.

~~~bash
export TASDS_CLAIM_TOKEN='paste-the-one-time-token-here'
python3 scripts/factory.py dispatch --workspace-dir ./factory-workspace --assignment-id PROJECT-A:TASK-001 --agent-id backend-01 --claim-token "$TASDS_CLAIM_TOKEN"
python3 scripts/factory.py dispatch --workspace-dir ./factory-workspace --assignment-id PROJECT-A:TASK-001 --agent-id backend-01 --claim-token "$TASDS_CLAIM_TOKEN" --execute --confirm "DISPATCH PROJECT-A:TASK-001 TO backend-01"
unset TASDS_CLAIM_TOKEN
~~~

Dispatch uses the existing Runtime. Do not run an unreviewed Provider CLI separately. Keep the claim alive with `collaboration.py heartbeat` for long-running manual coordination.

## 6. Independent review

After G4/G5 PASS, the assignment enters COLLAB_REVIEW. QA must be a different registered Agent from the implementation Agent. Security review is also required when the task sets `security_review_required=true`.

~~~bash
python3 scripts/collaboration.py review --workspace-dir ./factory-workspace --assignment-id PROJECT-A:TASK-001 --reviewer-agent-id qa-01 --decision approve --evidence-uri "https://ci.example/qa/123"
python3 scripts/collaboration.py review --workspace-dir ./factory-workspace --assignment-id PROJECT-A:TASK-001 --reviewer-agent-id security-01 --decision approve --evidence-uri "https://ci.example/security/123"
~~~

When every required reviewer approves, the assignment becomes SUCCEEDED. Evidence URI content is not fetched or verified by the local coordinator.

## 7. Board, recovery and daily operations

~~~bash
python3 scripts/collaboration.py board --workspace-dir ./factory-workspace
python3 scripts/factory.py report --workspace-dir ./factory-workspace
python3 scripts/quality.py report --project-dir ../project-a
~~~

For FAILED, BLOCKED_GATES or BLOCKED_REVIEW, inspect Runtime logs and retained worktrees. After fixing or documenting the recovery, an owner must explicitly approve a retry:

~~~bash
python3 scripts/collaboration.py retry --workspace-dir ./factory-workspace --assignment-id PROJECT-A:TASK-001 --approver owner --note "Reviewed root cause and approved a clean retry" --confirm "RETRY PROJECT-A:TASK-001"
~~~

The next Runtime attempt uses a new branch and worktree. Automatic retries, automatic merge, deployment and G6 approval are not enabled.

## 8. Operating limits

Factory supports concurrent claims for non-conflicting tasks but actual dispatch is serialized by a factory lock in 1.9. Local JSON state is not distributed consensus or tamper-proof audit. For multi-host teams, move claims, approvals and events into an authenticated transactional service before running distributed workers.
