# TASDS Factory Collaboration Example

Contains safe, non-secret starter profiles for a small delivery team:
- `agent-backend.example.json`: implementation Agent
- `agent-qa.example.json`: independent QA Agent
- `agent-security.example.json`: security review Agent
- `team-platform.example.json`: team membership map

Replace provider/model metadata with your approved environment. Never put API keys, access tokens, passwords, browser cookies or private keys in these files.

## Setup

~~~bash
python3 scripts/factory.py init --workspace-dir ./factory-workspace
python3 scripts/factory.py register-project --workspace-dir ./factory-workspace --project-dir ./your-project --project-id PROJECT-A
python3 scripts/factory.py register-agent --workspace-dir ./factory-workspace --agent-json examples/factory-workspace/agent-backend.example.json
python3 scripts/factory.py register-agent --workspace-dir ./factory-workspace --agent-json examples/factory-workspace/agent-qa.example.json
python3 scripts/factory.py register-agent --workspace-dir ./factory-workspace --agent-json examples/factory-workspace/agent-security.example.json
python3 scripts/collaboration.py team-register --workspace-dir ./factory-workspace --team-json examples/factory-workspace/team-platform.example.json
~~~

Continue with `factory.py plan`, approve the chosen Agent, claim the task, then use the claim token for controlled dispatch. See ASDS-013 for the full lifecycle.
