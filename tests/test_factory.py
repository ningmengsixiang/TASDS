"""Tests for TASDS factory planning, approvals and guarded runtime dispatch."""
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import factory
import runtime
import collaboration


class FactoryPlanningTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.workspace = Path(self.temp.name) / "workspace"
        self.workspace.mkdir()
        factory.init(self.workspace)
        self.project = self.workspace / "project"
        (self.project / ".tasds" / "tasks").mkdir(parents=True)
        (self.project / ".tasds" / "tasks" / "TASK-001.json").write_text(
            json.dumps({"task_id": "TASK-001", "title": "API", "owner_role": "backend", "depends_on": []}),
            encoding="utf-8",
        )
        factory.add_project(self.workspace, self.project, "P1")
        self.agent = {
            "agent_id": "backend-1", "role": "backend", "capabilities": ["api"],
            "provider": "local", "model": "mock", "max_concurrency": 1,
            "hourly_cost_usd": 1.0,
        }
        factory.add_agent(self.workspace, self.agent)
        self.qa_agent = {
            "agent_id": "qa-01", "role": "qa", "capabilities": ["acceptance"],
            "provider": "test", "model": "fixture", "max_concurrency": 1,
            "hourly_cost_usd": 0.0,
        }
        factory.add_agent(self.workspace, self.qa_agent)

    def tearDown(self):
        self.temp.cleanup()

    def test_plan_recommends_agent_without_enabling_dispatch(self):
        result, _ = factory.plan(self.workspace)
        self.assertEqual(result["assignments"][0]["status"], "RECOMMENDED")
        self.assertEqual(result["assignments"][0]["recommended_agent_id"], "backend-1")
        self.assertFalse(result["dispatch_enabled"])

    def test_approval_requires_exact_confirmation_and_logs_agent(self):
        factory.plan(self.workspace)
        with self.assertRaisesRegex(ValueError, "Exact confirmation"):
            factory.approve(self.workspace, "P1:TASK-001", "owner", "yes")
        approved = factory.approve(
            self.workspace, "P1:TASK-001", "owner", "APPROVE P1:TASK-001"
        )
        self.assertEqual(approved["status"], "APPROVED")
        self.assertEqual(approved["assigned_agent_id"], "backend-1")
        self.assertTrue((self.workspace / ".tasds-factory" / "approvals.jsonl").is_file())

    def test_replanning_preserves_approved_assignment_until_contract_changes(self):
        factory.plan(self.workspace)
        approved = factory.approve(
            self.workspace, "P1:TASK-001", "owner", "APPROVE P1:TASK-001"
        )
        first_agent = approved["assigned_agent_id"]
        result, _ = factory.plan(self.workspace)
        self.assertEqual(result["assignments"][0]["status"], "APPROVED")
        self.assertEqual(result["assignments"][0]["assigned_agent_id"], first_agent)

        task_file = self.project / ".tasds" / "tasks" / "TASK-001.json"
        task = json.loads(task_file.read_text(encoding="utf-8"))
        task["title"] = "Changed contract"
        task_file.write_text(json.dumps(task), encoding="utf-8")
        result, _ = factory.plan(self.workspace)
        self.assertEqual(result["assignments"][0]["status"], "RECOMMENDED")

    def test_agent_credential_fields_are_rejected(self):
        bad = {**self.agent, "access_token": "do-not-store"}
        with self.assertRaisesRegex(ValueError, "credentials"):
            factory.add_agent(self.workspace, bad)

    def test_bind_adapter_requires_absolute_executable(self):
        script = self.workspace / "agent-adapter"
        script.write_text("#!/bin/sh\\nexit 0\\n", encoding="utf-8")
        script.chmod(0o755)
        bound = factory.bind_adapter(self.workspace, "backend-1", str(script))
        self.assertEqual(bound["adapter_executable"], str(script.resolve()))
        with self.assertRaisesRegex(ValueError, "absolute path"):
            factory.bind_adapter(self.workspace, "backend-1", "relative-adapter")

    def test_approval_rejects_task_contract_changed_after_plan(self):
        factory.plan(self.workspace)
        task_file = self.project / ".tasds" / "tasks" / "TASK-001.json"
        task = json.loads(task_file.read_text(encoding="utf-8"))
        task["title"] = "Changed after plan"
        task_file.write_text(json.dumps(task), encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "TASK contract changed"):
            factory.approve(self.workspace, "P1:TASK-001", "owner", "APPROVE P1:TASK-001")

    def test_unmatched_agent_is_unassigned(self):
        registry = factory.load(self.workspace)
        registry["agents"][0]["role"] = "qa"
        factory.write(factory.rp(self.workspace), registry)
        result, _ = factory.plan(self.workspace)
        self.assertEqual(result["assignments"][0]["status"], "UNASSIGNED")

    def test_unfinished_dependency_blocks_assignment(self):
        task_file = self.project / ".tasds" / "tasks" / "TASK-001.json"
        task = json.loads(task_file.read_text(encoding="utf-8"))
        task["depends_on"] = ["TASK-000"]
        task_file.write_text(json.dumps(task), encoding="utf-8")
        result, _ = factory.plan(self.workspace)
        self.assertEqual(result["assignments"][0]["status"], "BLOCKED_DEPENDENCY")

    def test_portfolio_and_dashboard_escape_untrusted_text(self):
        registry = factory.load(self.workspace)
        registry["projects"][0]["project_id"] = "<script>"
        factory.write(factory.rp(self.workspace), registry)
        report = factory.portfolio(self.workspace)
        self.assertIn("&lt;script&gt;", factory.page(report))


class FactoryDispatchIntegrationTests(unittest.TestCase):
    TASK = {
        "task_id": "TASK-001", "title": "Create a module",
        "requirement_ids": ["REQ-001"], "owner_role": "backend",
        "depends_on": [], "allowed_paths": ["src/**"],
        "forbidden_paths": ["src/private/**"], "acceptance_criteria": ["AC-001"],
        "tests": [{"test_id": "TEST-001", "command": "not executed by Runtime", "required": True}],
    }

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        base = Path(self.temp.name)
        self.workspace = base / "factory"
        self.workspace.mkdir()
        factory.init(self.workspace)
        self.project = base / "project"
        self.project.mkdir()
        self.git(self.project, "init", "-b", "main")
        self.git(self.project, "config", "user.email", "tasds@example.test")
        self.git(self.project, "config", "user.name", "TASDS Factory Test")
        task_dir = self.project / ".tasds" / "tasks"
        task_dir.mkdir(parents=True)
        (task_dir / "TASK-001.json").write_text(json.dumps(self.TASK), encoding="utf-8")
        (self.project / "README.md").write_text("# Fixture\n", encoding="utf-8")
        self.git(self.project, "add", "README.md", ".tasds/tasks/TASK-001.json")
        self.git(self.project, "commit", "-m", "fixture")
        runtime.init(self.project)

        self.adapter = base / "fake-agent.py"
        self.adapter.write_text(
            "#!/usr/bin/env python3\n"
            "import json, pathlib, subprocess, sys\n"
            "req=json.load(sys.stdin); ws=pathlib.Path(req['workspace'])\n"
            "(ws/'src').mkdir(parents=True,exist_ok=True)\n"
            "(ws/'src'/'module.py').write_text('VALUE = 1\\n',encoding='utf-8')\n"
            "subprocess.run(['git','add','src/module.py'],cwd=ws,check=True)\n"
            "subprocess.run(['git','commit','-m','TASK-001 implementation'],cwd=ws,check=True,stdout=subprocess.PIPE)\n"
            "print(json.dumps({'protocol_version':'1.0','task_id':'TASK-001','status':'succeeded',"
            "'review':{'status':'approved','reviewer':'independent-reviewer','evidence_uri':'https://example.test/review/1','findings':[]},"
            "'test_runs':[{'test_id':'TEST-001','status':'passed','evidence_uri':'https://example.test/test/1'}],"
            "'acceptance':[{'criterion_id':'AC-001','status':'passed','evidence_uri':'https://example.test/acceptance/1'}]}))\n",
            encoding="utf-8",
        )
        self.adapter.chmod(0o755)
        cfg_path = runtime.paths(self.project)["config"]
        cfg = runtime.read_json(cfg_path)
        cfg["execution"]["enabled"] = True
        cfg["execution"]["adapter"]["executable"] = str(self.adapter)
        runtime.write_json(cfg_path, cfg)

        self.agent = {
            "agent_id": "backend-01", "role": "backend", "capabilities": ["python"],
            "provider": "test", "model": "fixture", "max_concurrency": 1,
            "hourly_cost_usd": 0.0, "adapter_executable": str(self.adapter),
        }
        factory.add_project(self.workspace, self.project, "PROJECT-A")
        factory.add_agent(self.workspace, self.agent)
        self.qa_agent = {
            "agent_id": "qa-01", "role": "qa", "capabilities": ["acceptance"],
            "provider": "test", "model": "fixture", "max_concurrency": 1,
            "hourly_cost_usd": 0.0,
        }
        factory.add_agent(self.workspace, self.qa_agent)
        runtime.prepare(self.project)
        factory.plan(self.workspace)
        factory.approve(
            self.workspace, "PROJECT-A:TASK-001", "human-owner",
            "APPROVE PROJECT-A:TASK-001",
        )

    def tearDown(self):
        self.temp.cleanup()

    @staticmethod
    def git(cwd, *args):
        return subprocess.run(
            ["git", *args], cwd=cwd, check=True, text=True,
            stdout=subprocess.PIPE, stderr=subprocess.PIPE,
        )

    def test_dry_run_does_not_create_worktree(self):
        result = factory.dispatch_assignment(self.workspace, "PROJECT-A:TASK-001")
        self.assertEqual(result["mode"], "dry_run")
        self.assertFalse(Path(result["runtime"]["workspace"]).exists())

    def test_dry_run_is_available_when_runtime_execution_is_disabled(self):
        cfg_path = runtime.paths(self.project)["config"]
        cfg = runtime.read_json(cfg_path)
        cfg["execution"]["enabled"] = False
        runtime.write_json(cfg_path, cfg)
        result = factory.dispatch_assignment(self.workspace, "PROJECT-A:TASK-001")
        self.assertEqual(result["mode"], "dry_run")

    def test_unapproved_assignment_cannot_be_dispatched(self):
        plan_path = self.workspace / ".tasds-factory" / "assignment-plan.json"
        data = factory.read(plan_path)
        data["assignments"][0]["status"] = "RECOMMENDED"
        factory.write(plan_path, data)
        with self.assertRaisesRegex(ValueError, "APPROVED"):
            factory.dispatch_assignment(self.workspace, "PROJECT-A:TASK-001")

    def test_execute_requires_valid_collaboration_claim(self):
        with self.assertRaisesRegex(ValueError, "claim token"):
            factory.dispatch_assignment(
                self.workspace, "PROJECT-A:TASK-001", execute=True,
                confirm="DISPATCH PROJECT-A:TASK-001 TO backend-01",
            )

    def test_plan_preserves_collaboration_review_after_evidence_exists(self):
        lease = collaboration.claim(self.workspace, "PROJECT-A:TASK-001", "backend-01")
        result = factory.dispatch_assignment(
            self.workspace, "PROJECT-A:TASK-001", execute=True,
            confirm="DISPATCH PROJECT-A:TASK-001 TO backend-01",
            claim_token=lease["claim_token"],
        )
        self.assertEqual(result["factory_status"], "COLLAB_REVIEW")
        replanned, _ = factory.plan(self.workspace)
        row = next(x for x in replanned["assignments"] if x["assignment_id"] == "PROJECT-A:TASK-001")
        self.assertEqual(row["status"], "COLLAB_REVIEW")

    def test_execute_requires_factory_confirmation(self):
        with self.assertRaisesRegex(ValueError, "Exact confirmation"):
            factory.dispatch_assignment(
                self.workspace, "PROJECT-A:TASK-001",
                execute=True, confirm="yes",
            )

    def test_dispatch_calls_runtime_and_records_gates(self):
        lease = collaboration.claim(self.workspace, "PROJECT-A:TASK-001", "backend-01")
        result = factory.dispatch_assignment(
            self.workspace, "PROJECT-A:TASK-001", execute=True,
            confirm="DISPATCH PROJECT-A:TASK-001 TO backend-01",
            claim_token=lease["claim_token"],
        )
        self.assertEqual(result["status"], "succeeded")
        self.assertEqual(result["G4"], "PASS")
        self.assertEqual(result["G5"], "PASS")
        self.assertEqual(result["factory_status"], "COLLAB_REVIEW")
        self.assertEqual(result["required_review_roles"], ["qa"])
        review = collaboration.review(
            self.workspace, "PROJECT-A:TASK-001", "qa-01", "approve",
            "https://example.test/qa/001", "Acceptance and regression checks completed",
        )
        self.assertEqual(review["status"], "SUCCEEDED")
        plan = factory.read(self.workspace / ".tasds-factory" / "assignment-plan.json")
        self.assertEqual(plan["assignments"][0]["status"], "SUCCEEDED")
        log = (self.workspace / ".tasds-factory" / "dispatch-events.jsonl").read_text(encoding="utf-8")
        self.assertIn("dispatch.completed", log)

    def test_dispatch_rejects_runtime_adapter_mismatch(self):
        registry = factory.load(self.workspace)
        registry["agents"][0]["adapter_executable"] = str(self.project / "wrong-agent")
        factory.write(factory.rp(self.workspace), registry)
        with self.assertRaisesRegex(ValueError, "does not match"):
            factory.dispatch_assignment(self.workspace, "PROJECT-A:TASK-001")


if __name__ == "__main__":
    unittest.main()
