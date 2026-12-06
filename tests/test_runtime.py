"""Integration tests for the controlled TASDS Agent runtime."""
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import runtime  # noqa: E402


TASK = {
    "task_id": "TASK-001",
    "title": "Implement a sample module",
    "requirement_ids": ["REQ-001"],
    "owner_role": "backend",
    "depends_on": [],
    "allowed_paths": ["src/**"],
    "forbidden_paths": ["src/private/**"],
    "acceptance_criteria": ["AC-001"],
    "tests": [{"test_id": "TEST-001", "command": "python -m unittest", "required": True}],
}


class RuntimeTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name) / "project"
        self.root.mkdir()
        self.git(self.root, "init", "-b", "main")
        self.git(self.root, "config", "user.email", "tasds@example.test")
        self.git(self.root, "config", "user.name", "TASDS Test")
        (self.root / "README.md").write_text("# Fixture\n", encoding="utf-8")
        task_file = self.root / ".tasds" / "tasks" / "TASK-001.json"
        task_file.parent.mkdir(parents=True)
        task_file.write_text(json.dumps(TASK), encoding="utf-8")
        self.git(self.root, "add", "README.md", ".tasds/tasks/TASK-001.json")
        self.git(self.root, "commit", "-m", "fixture")
        runtime.init(self.root)

    def tearDown(self):
        self.temp.cleanup()

    @staticmethod
    def git(cwd, *args):
        return subprocess.run(
            ["git", *args], cwd=cwd, check=True,
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
        )

    def configure_adapter(self):
        adapter = self.root.parent / "fake-agent.py"
        adapter.write_text(
            "#!/usr/bin/env python3\n"
            "import json, pathlib, subprocess, sys\n"
            "req = json.load(sys.stdin)\n"
            "ws = pathlib.Path(req['workspace'])\n"
            "(ws / 'src').mkdir(parents=True, exist_ok=True)\n"
            "(ws / 'src' / 'module.py').write_text('VALUE = 1\\n', encoding='utf-8')\n"
            "subprocess.run(['git', 'add', 'src/module.py'], cwd=ws, check=True)\n"
            "subprocess.run(['git', 'commit', '-m', 'TASK-001 implementation'], cwd=ws, check=True, stdout=subprocess.PIPE)\n"
            "print(json.dumps({"
            "'protocol_version':'1.0','task_id':'TASK-001','status':'succeeded',"
            "'review':{'status':'approved','reviewer':'independent-reviewer',"
            "'evidence_uri':'https://example.test/review/1','findings':[]},"
            "'test_runs':[{'test_id':'TEST-001','status':'passed','evidence_uri':'https://example.test/test/1'}],"
            "'acceptance':[{'criterion_id':'AC-001','status':'passed','evidence_uri':'https://example.test/acceptance/1'}],"
            "'telemetry':{'provider':'test-provider','model':'test-model','prompt_tokens':120,"
            "'completion_tokens':30,'total_tokens':150,'cost_usd':0.004,'duration_ms':950}"
            "}))\n",
            encoding="utf-8",
        )
        adapter.chmod(0o755)
        config = runtime.read_json(runtime.paths(self.root)["config"])
        config["execution"]["enabled"] = True
        config["execution"]["adapter"]["executable"] = str(adapter)
        runtime.write_json(runtime.paths(self.root)["config"], config)

    def test_init_is_disabled_by_default(self):
        cfg = runtime.read_json(runtime.paths(self.root)["config"])
        self.assertFalse(cfg["execution"]["enabled"])
        self.assertEqual(cfg["execution"]["adapter"]["executable"], "")

    def test_prepare_and_dispatch_dry_run(self):
        manifest = runtime.prepare(self.root)
        self.assertEqual(manifest["task_count"], 1)
        result = runtime.dispatch(self.root, "TASK-001")
        self.assertEqual(result["mode"], "dry_run")
        self.assertEqual(result["confirm_required"], "RUN TASK-001")
        self.assertFalse(Path(result["workspace"]).exists())

    def test_execute_requires_exact_confirmation(self):
        runtime.prepare(self.root)
        self.configure_adapter()
        with self.assertRaisesRegex(ValueError, "Exact confirmation"):
            runtime.dispatch(self.root, "TASK-001", execute=True, confirm="yes")

    def test_execute_requires_enablement(self):
        runtime.prepare(self.root)
        with self.assertRaisesRegex(ValueError, "execution.enabled=false"):
            runtime.dispatch(self.root, "TASK-001", execute=True, confirm="RUN TASK-001")

    def test_execute_creates_worktree_and_audited_evidence(self):
        runtime.prepare(self.root)
        self.configure_adapter()
        result = runtime.dispatch(self.root, "TASK-001", execute=True, confirm="RUN TASK-001")
        self.assertEqual(result["status"], "succeeded")
        self.assertEqual(result["G4"], "PASS")
        self.assertEqual(result["G5"], "PASS")
        self.assertEqual(result["changed_files"], ["src/module.py"])
        evidence = runtime.read_json(runtime.paths(self.root)["evidence"] / "TASK-001.json")
        self.assertEqual(evidence["commit_sha"], result["commit_sha"])
        self.assertEqual(evidence["branch"], "tasds/TASK-001")
        self.assertEqual(evidence["telemetry"]["total_tokens"], 150)
        self.assertTrue(Path(result["workspace"]).exists())
        event_lines = runtime.paths(self.root)["events"].read_text(encoding="utf-8").splitlines()
        event_types = [json.loads(line)["event_type"] for line in event_lines]
        self.assertIn("task.started", event_types)
        self.assertIn("task.completed", event_types)

    def test_failed_attempt_can_retry_in_a_fresh_branch_and_worktree(self):
        runtime.prepare(self.root)
        adapter = self.root.parent / "fake-agent.py"
        adapter.write_text("#!/bin/sh\\nexit 1\\n", encoding="utf-8")
        adapter.chmod(0o755)
        config = runtime.read_json(runtime.paths(self.root)["config"])
        config["execution"]["enabled"] = True
        config["execution"]["adapter"]["executable"] = str(adapter)
        runtime.write_json(runtime.paths(self.root)["config"], config)
        with self.assertRaisesRegex(RuntimeError, "Adapter exited"):
            runtime.dispatch(self.root, "TASK-001", execute=True, confirm="RUN TASK-001")
        first = runtime.status(self.root)["tasks"]["TASK-001"]
        self.assertEqual(first["attempts"], 1)
        self.configure_adapter()
        second = runtime.dispatch(self.root, "TASK-001", execute=True, confirm="RUN TASK-001")
        self.assertEqual(second["status"], "succeeded")
        self.assertEqual(second["branch"], "tasds/TASK-001-retry-2")
        self.assertTrue(second["workspace"].endswith("TASK-001-retry-2"))
        self.assertTrue(Path(second["workspace"]).exists())
        self.assertNotIn("error", runtime.status(self.root)["tasks"]["TASK-001"])

    def test_uncommitted_primary_changes_block_execution(self):
        runtime.prepare(self.root)
        self.configure_adapter()
        (self.root / "local-edit.txt").write_text("not committed\n", encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "uncommitted source changes"):
            runtime.dispatch(self.root, "TASK-001", execute=True, confirm="RUN TASK-001")

    def test_contract_change_invalidates_previous_state_and_archives_evidence(self):
        runtime.prepare(self.root)
        evidence = runtime.paths(self.root)["evidence"] / "TASK-001.json"
        runtime.write_json(evidence, {"old": True})
        task_file = self.root / ".tasds" / "tasks" / "TASK-001.json"
        task = json.loads(task_file.read_text(encoding="utf-8"))
        task["title"] = "Changed contract"
        task_file.write_text(json.dumps(task), encoding="utf-8")
        new_state = runtime.state_for(self.root, [task])
        self.assertEqual(new_state["tasks"]["TASK-001"]["status"], "pending")
        self.assertFalse(evidence.exists())
        archives = list(runtime.paths(self.root)["logs"].glob("TASK-001-evidence-*.json"))
        self.assertEqual(len(archives), 1)

    def test_adapter_response_requires_task_identity(self):
        valid = {
            "protocol_version": "1.0", "task_id": "TASK-001", "status": "succeeded",
            "review": {}, "test_runs": [], "acceptance": [],
        }
        self.assertEqual(runtime.adapter_response(json.dumps(valid), "TASK-001")["status"], "succeeded")
        with self.assertRaises(ValueError):
            runtime.adapter_response(json.dumps(valid), "TASK-002")

    def test_telemetry_rejects_invalid_cost_and_token_totals(self):
        with self.assertRaisesRegex(ValueError, "cost_usd"):
            runtime.validate_telemetry({"cost_usd": -0.01})
        with self.assertRaisesRegex(ValueError, "total_tokens"):
            runtime.validate_telemetry({
                "prompt_tokens": 10, "completion_tokens": 5, "total_tokens": 99,
            })

    def test_config_rejects_untrusted_environment_variable_names(self):
        config = runtime.read_json(runtime.paths(self.root)["config"])
        config["execution"]["env_allowlist"] = ["PATH", "PATH;touch"]
        runtime.write_json(runtime.paths(self.root)["config"], config)
        with self.assertRaisesRegex(ValueError, "env_allowlist"):
            runtime.config(self.root)


if __name__ == "__main__":
    unittest.main()
