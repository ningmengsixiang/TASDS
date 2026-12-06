# TASDS 1.9 Collaboration Engine — Architecture and Protocol

## 1. Component architecture

~~~mermaid
flowchart TB
    PO[Product Owner / PM] --> PL[Factory Planner]
    REG[Factory Registry] --> PL
    TASKS[Project TASK Contracts] --> PL
    PL --> AP[Assignment Plan]
    AP --> CO[Collaboration Coordinator]
    TEAM[Team and Role Registry] --> CO
    CO --> LEASE[Lease / Heartbeat / Release]
    CO --> LOCKS[Shared Resource and Path Locks]
    CO --> HANDOFF[Handoff Ledger]
    CO --> DISPATCH[Guarded Dispatch]
    DISPATCH --> RT[Project TASDS Runtime]
    RT --> ADAPTER[Reviewed Agent Adapter]
    ADAPTER --> GATES[G4 / G5 Evidence Audit]
    GATES --> REVIEW[Independent QA / Security Review]
    REVIEW --> DONE[Factory SUCCEEDED]
    CO --> BOARD[Read-only Collaboration Board]
    REVIEW --> EVENTS[Append-only Local Events]
    LEASE --> EVENTS
    HANDOFF --> EVENTS
~~~

## 2. Trust boundaries

| Boundary | Inputs | Controls | Explicit non-goals |
|---|---|---|---|
| Factory Registry | Agent/project metadata | Unique IDs, role matching, reject credential-like keys | No provider secrets or identity proof |
| Planner | TASK contracts and plans | dependency order, capacity, registered role | Does not run or dispatch Agents |
| Coordinator | approved assignments | lease token hashes, expiry, concurrency and path/resource locks | Local JSON is not distributed consensus |
| Runtime | task + adapter protocol | explicit enablement, per-task phrase, worktree, Git ancestry, allowed paths | Git worktree is not an OS sandbox |
| Review Gate | evidence URI and reviewer role | reviewer differs from implementer; required role checks | Evidence URI contents are not fetched or verified |
| Event Ledger | lifecycle metadata | append-only local JSONL, no tokens | Not tamper-proof or signed audit |

Production use should run adapters under a low-privilege OS identity or isolated container/VM, with scoped credentials, egress controls, quotas and reviewed binaries.

## 3. End-to-end sequence

~~~mermaid
sequenceDiagram
    actor Owner as Owner / PM
    participant Planner as Factory Planner
    participant Coord as Collaboration Coordinator
    participant Agent as Implementation Agent
    participant Runtime as Project Runtime
    participant QA as QA / Security Agent

    Owner->>Planner: plan tasks and review candidates
    Planner-->>Owner: RECOMMENDED assignment
    Owner->>Planner: approve assignment + Agent ID
    Owner->>Coord: claim assignment
    Coord-->>Agent: one-time claim token + lease
    Agent->>Coord: heartbeat / resource reservation
    Owner->>Runtime: Dry-run then explicit dispatch
    Runtime->>Agent: TASK contract in isolated worktree
    Agent->>Runtime: commit + adapter response
    Runtime->>Runtime: verify branch, ancestry, clean tree, paths
    Runtime->>Runtime: audit G4/G5
    Runtime-->>Coord: COLLAB_REVIEW or BLOCKED_GATES
    Coord->>Coord: release claim and append events
    Owner->>QA: request independent review
    QA->>Coord: review decision + evidence URI
    alt all required roles approve
        Coord-->>Owner: SUCCEEDED
    else review rejected
        Coord-->>Owner: BLOCKED_REVIEW
        Owner->>Coord: explicitly approve retry after recovery
        Coord-->>Agent: new attempt branch/worktree
    end
~~~

## 4. Assignment and review state model

~~~mermaid
stateDiagram-v2
    [*] --> RECOMMENDED
    RECOMMENDED --> APPROVED: human assignment approval
    APPROVED --> CLAIMED: valid lease acquired
    CLAIMED --> RUNNING: explicit dispatch
    RUNNING --> BLOCKED_GATES: G4/G5 fail or runtime error
    RUNNING --> COLLAB_REVIEW: G4/G5 pass
    COLLAB_REVIEW --> BLOCKED_REVIEW: reviewer rejects
    COLLAB_REVIEW --> SUCCEEDED: all required roles approve
    BLOCKED_REVIEW --> APPROVED: manual retry approval
    BLOCKED_GATES --> APPROVED: manual retry approval
~~~

A lease is a separate coordination record, not a replacement for the assignment status. Expired leases are reclaimable; they do not imply that the Agent failed or that its code changes are safe to delete.

## 5. Parallelism and resource locking

Claims can be held concurrently when:
- Agent active claims stay below its `max_concurrency`;
- no `shared_resources` keys overlap;
- allowed path scopes do not overlap under the conservative pattern-root check;
- each task is approved and all dependency assignments are fully SUCCEEDED.

The 1.9 Factory dispatcher deliberately keeps a factory-wide dispatch lock while mutating the assignment plan and running Runtime. Thus claim/coordination supports bounded concurrency, but actual Adapter invocations remain serialized. A future worker-pool implementation must replace the shared JSON plan with transactional storage or per-assignment records before enabling concurrent dispatch.

## 6. Retry isolation

Attempt 1 uses `tasds/TASK-001` and its dedicated worktree. Subsequent approved attempts use `tasds/TASK-001-retry-2`, `tasds/TASK-001-retry-3`, and separate worktree directories. Prior branches and worktrees are retained for review. Old active evidence is archived when the next successful Adapter response is ready to replace it. Max attempts default to three; automatic retry is disabled.

## 7. State and event files

| File | Purpose | Data sensitivity |
|---|---|---|
| `.tasds-factory/factory.json` | projects, Agent profiles and Adapter bindings | internal metadata; no credentials |
| `.tasds-factory/assignment-plan.json` | approvals, assignment and Runtime status | internal project data |
| `.tasds-factory/collaboration.json` | teams, token hashes, leases, reviews, handoffs, retry counts | restricted coordination state |
| `.tasds-factory/collaboration-events.jsonl` | claim/review/handoff/retry events | audit metadata; no raw claim tokens |
| `.tasds-factory/dispatch-events.jsonl` | Runtime dispatch outcomes | project metadata |
| `.tasds/runtime/state.json` | per-project execution attempts and outcomes | project metadata |
| `.tasds/runtime/events.jsonl` | Runtime lifecycle/telemetry events | no prompts or raw model output |

All local JSON files are operational artifacts, not signed records. Protect factory workspaces with filesystem permissions, encryption at rest and backups appropriate to the project classification.

## 8. Known limitations

- No model vendor API is bundled. Provider access happens only through a reviewed adapter executable.
- Agent capabilities are declared by registry owners; no benchmark-based competency score is inferred.
- Claims and JSON files are local to one shared workspace; multi-host deployments need a service database, authenticated identity and distributed locking.
- Factory dispatch currently serializes actual Adapter invocation.
- QA/Security evidence URIs are recorded but their content, reviewer identity and process lineage are not cryptographically verified.
- Cost rates are manually registered; without measured task hours or reconciled invoices, project margin cannot be calculated.
