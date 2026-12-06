# Multi-Agent Collaboration Runbook

## Before execution
1. Verify PRD/SDD/TASK and G1-G3 traceability.
2. Register specialist Agents and create a team.
3. Configure and review the project Runtime Adapter, environment allowlist and OS isolation.
4. Run factory.py plan, select an Agent and record human approval.

## During execution
1. Acquire a collaboration claim and protect its token.
2. Check path/resource conflicts before claiming another task.
3. Keep the lease alive with heartbeat; release it when work is handed off or stopped.
4. Dispatch through Factory/Runtime only. Do not invoke provider CLIs outside the approved adapter.

## After execution
1. Inspect G4/G5; blocked tasks are not complete.
2. Require independent QA review and Security review for sensitive tasks.
3. Record review evidence and handoff notes.
4. For failures, inspect retained logs/worktrees, record recovery, and request explicit retry approval.
5. Rebuild the Collaboration Board and quality reports.

## Stop conditions
- Missing/expired/invalid claim token.
- Conflicting path scopes or shared resources.
- Agent role/team membership mismatch.
- Runtime adapter mismatch, disabled execution or dirty primary worktree.
- Failed tests, unresolved review findings or missing evidence.
- Attempt limit reached.
