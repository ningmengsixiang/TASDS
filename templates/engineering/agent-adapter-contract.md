# TASDS Agent Adapter Contract 1.0

## 1. Purpose

An adapter connects TASDS Runtime to a specific coding Agent, IDE automation service, or approved local orchestration tool. It is a trusted executable configured by the repository owner. Runtime does not bundle vendor credentials or assume an Agent provider.

## 2. Invocation

- Runtime starts the configured absolute executable with a fixed argument array and \`shell=false\`.
- Working directory is the dedicated TASK Git worktree.
- One UTF-8 JSON request is sent to stdin. One JSON response is expected on stdout.
- stderr is captured in \`.tasds/runtime/logs/TASK-###.stderr.log\`.
- Timeout and inherited environment variables are bounded by runtime config.
- Adapter must not merge, push, deploy, migrate production data, or change the primary worktree.

## 3. Request

~~~json
{
  "protocol_version": "1.0",
  "task": {"task_id": "TASK-001"},
  "project_root": "/workspace/project",
  "workspace": "/workspace/project-workspaces/TASK-001",
  "base_commit": "0123456789abcdef",
  "instructions": ["Follow the TASK contract", "Commit changes on the assigned branch"]
}
~~~

The actual \`task\` value is the complete validated TASK contract, not the abbreviated example above.

## 4. Response

~~~json
{
  "protocol_version": "1.0",
  "task_id": "TASK-001",
  "status": "succeeded",
  "summary": "Implemented the scoped change",
  "review": {
    "status": "approved",
    "reviewer": "review-agent-or-human",
    "evidence_uri": "https://ci.example/reviews/123",
    "findings": []
  },
  "test_runs": [
    {"test_id": "TEST-001", "status": "passed", "evidence_uri": "https://ci.example/tests/123"}
  ],
  "acceptance": [
    {"criterion_id": "AC-001", "status": "passed", "evidence_uri": "https://ci.example/acceptance/123"}
  ]
}
~~~

Allowed test/acceptance statuses are \`passed\`, \`failed\`, and \`not_run\`. Only \`passed\` plus a non-empty evidence URI can satisfy G5. Review must be approved and unresolved findings must be absent for G4.

## 5. Adapter obligations

1. Read the TASK, linked REQ/design, dependency results, and workspace instructions.
2. Modify only allowed paths; run the tests required by the TASK.
3. Commit the result on the assigned branch. Do not leave uncommitted or untracked files.
4. Provide actual test/review/acceptance records. Do not fabricate logs, URLs, reviewer identities, or outcomes.
5. Return the protocol response only after completion; non-zero exit means adapter failure.

## 6. Trust boundary

A JSON response is an assertion, not cryptographic proof. Runtime independently checks Git branch, commit ancestry, cleanliness, changed paths, and evidence structure. It does not verify the content of URLs, test process identity, code-review independence, or adapter binary integrity.

Treat the adapter as privileged code. Use a dedicated OS account/container/VM, short-lived scoped credentials, outbound network controls, resource limits, and a reviewed executable. Do not store API keys or tokens in the repository runtime config.
