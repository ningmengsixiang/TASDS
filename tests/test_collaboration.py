"""Unit tests for TASDS collaboration leases, resource locks and review gates."""
import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import collaboration
import factory


class CollaborationTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.workspace = Path(self.temp.name) / "factory"
        self.workspace.mkdir()
        factory.init(self.workspace)
        self.project = Path(self.temp.name) / "project"
        task_dir = self.project / ".tasds" / "tasks"
        task_dir.mkdir(parents=True)
        task_1 = {
            "task_id": "TASK-001", "title": "API module", "owner_role": "backend",
            "depends_on": [], "allowed_paths": ["src/**"],
            "shared_resources": ["schema:main"],
            "acceptance_criteria": ["AC-001"], "tests": [{"test_id": "TEST-001", "command": "pytest"}],
        }
        task_2 = {
            "task_id": "TASK-002", "title": "API tests", "owner_role": "backend",
            "depends_on": [], "allowed_paths": ["src/api/**"],
            "shared_resources": ["schema:main"],
            "acceptance_criteria": ["AC-002"], "tests": [{"test_id": "TEST-002", "command": "pytest"}],
        }
        for task in (task_1, task_2):
            (task_dir / f'{task["task_id"]}.json').write_text(json.dumps(task), encoding="utf-8")
        factory.add_project(self.workspace, self.project, "P1")
        self.backend = {
            "agent_id": "backend-1", "role": "backend", "capabilities": ["python"],
            "provider": "local", "model": "mock", "max_concurrency": 2, "hourly_cost_usd": 1,
        }
        self.qa = {
            "agent_id": "qa-1", "role": "qa", "capabilities": ["test"],
            "provider": "local", "model": "mock", "max_concurrency": 2, "hourly_cost_usd": 1,
        }
        self.security = {
            "agent_id": "security-1", "role": "security", "capabilities": ["security-review"],
            "provider": "local", "model": "mock", "max_concurrency": 1, "hourly_cost_usd": 2,
        }
        for agent in (self.backend, self.qa, self.security):
            factory.add_agent(self.workspace, agent)
        factory.plan(self.workspace)
        for task_id in ("TASK-001", "TASK-002"):
            factory.approve(self.workspace, f"P1:{task_id}", "owner", f"APPROVE P1:{task_id}")
        self.team_file = self.workspace / "team.json"
        self.team_file.write_text(json.dumps({
            "team_id": "platform", "name": "Platform Team",
            "member_agent_ids": ["backend-1", "qa-1", "security-1"],
            "coordinator_agent_id": "qa-1",
        }), encoding="utf-8")

    def tearDown(self):
        self.temp.cleanup()

    def test_claim_rejects_task_contract_changed_after_approval(self):
        task_path = self.project / ".tasds" / "tasks" / "TASK-001.json"
        task = json.loads(task_path.read_text(encoding="utf-8"))
        task["title"] = "Edited after approval"
        task_path.write_text(json.dumps(task), encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "TASK contract changed"):
            collaboration.claim(self.workspace, "P1:TASK-001", "backend-1")

    def test_dependency_requires_full_factory_completion_before_claim(self):
        task_path = self.project / ".tasds" / "tasks" / "TASK-002.json"
        task = json.loads(task_path.read_text(encoding="utf-8"))
        task["depends_on"] = ["TASK-001"]
        task_path.write_text(json.dumps(task), encoding="utf-8")
        plan, path = factory.plan(self.workspace)
        second = next(row for row in plan["assignments"] if row["task_id"] == "TASK-002")
        self.assertEqual(second["status"], "BLOCKED_DEPENDENCY")
        second["status"] = "APPROVED"
        second["assigned_agent_id"] = "backend-1"
        factory.write(path, plan)
        with self.assertRaisesRegex(ValueError, "has not passed runtime and collaboration review"):
            collaboration.claim(self.workspace, "P1:TASK-002", "backend-1")

    def test_team_registration_validates_members(self):
        collaboration.register_team(self.workspace, json.loads(self.team_file.read_text()))
        data = collaboration.load(self.workspace)
        self.assertEqual(data["teams"][0]["team_id"], "platform")
        bad = {"team_id": "missing", "name": "Missing", "member_agent_ids": ["unknown"]}
        with self.assertRaisesRegex(ValueError, "Unknown team members"):
            collaboration.register_team(self.workspace, bad)

    def test_claim_token_is_hashed_and_heartbeat_release_work(self):
        token = collaboration.claim(self.workspace, "P1:TASK-001", "backend-1")["claim_token"]
        state = collaboration.load(self.workspace)
        stored = state["claims"]["P1:TASK-001"]["token_sha256"]
        self.assertNotEqual(stored, token)
        self.assertTrue(collaboration.validate_dispatch_claim(self.workspace, "P1:TASK-001", "backend-1", token))
        with self.assertRaisesRegex(ValueError, "Invalid collaboration claim token"):
            collaboration.validate_dispatch_claim(self.workspace, "P1:TASK-001", "backend-1", "wrong-token")
        beat = collaboration.heartbeat(self.workspace, "P1:TASK-001", "backend-1", token, 1200)
        self.assertTrue(beat["expires_at"])
        collaboration.release(self.workspace, "P1:TASK-001", "backend-1", token)
        with self.assertRaisesRegex(ValueError, "No active claim"):
            collaboration.validate_dispatch_claim(self.workspace, "P1:TASK-001", "backend-1", token)

    def test_path_and_shared_resource_locks_block_conflicting_claim(self):
        first = collaboration.claim(self.workspace, "P1:TASK-001", "backend-1")
        with self.assertRaisesRegex(ValueError, "Resource conflict"):
            collaboration.claim(self.workspace, "P1:TASK-002", "backend-1")
        collaboration.release(self.workspace, "P1:TASK-001", "backend-1", first["claim_token"])

    def test_same_path_patterns_in_different_projects_do_not_conflict(self):
        second_project = Path(self.temp.name) / "project-two"
        second_tasks = second_project / ".tasds" / "tasks"
        second_tasks.mkdir(parents=True)
        task = {
            "task_id": "TASK-0100", "title": "Separate project code",
            "owner_role": "backend", "depends_on": [],
            "allowed_paths": ["src/**"], "shared_resources": [],
        }
        (second_tasks / "TASK-0100.json").write_text(json.dumps(task), encoding="utf-8")
        factory.add_project(self.workspace, second_project, "P2")
        registry = factory.load(self.workspace)
        next(agent for agent in registry["agents"] if agent["agent_id"] == "backend-1")["max_concurrency"] = 3
        factory.write(factory.rp(self.workspace), registry)
        factory.plan(self.workspace)
        factory.approve(self.workspace, "P2:TASK-0100", "owner", "APPROVE P2:TASK-0100")
        first = collaboration.claim(self.workspace, "P1:TASK-001", "backend-1")
        second = collaboration.claim(self.workspace, "P2:TASK-0100", "backend-1")
        self.assertNotEqual(first["claim_token"], second["claim_token"])
        collaboration.release(self.workspace, "P1:TASK-001", "backend-1", first["claim_token"])
        collaboration.release(self.workspace, "P2:TASK-0100", "backend-1", second["claim_token"])

    def test_lease_expiry_allows_reclaim(self):
        first = collaboration.claim(self.workspace, "P1:TASK-001", "backend-1")
        state = collaboration.load(self.workspace)
        state["claims"]["P1:TASK-001"]["expires_at"] = "2000-01-01T00:00:00+00:00"
        collaboration.write(collaboration.config_path(self.workspace), state)
        second = collaboration.claim(self.workspace, "P1:TASK-001", "backend-1")
        self.assertNotEqual(first["claim_token"], second["claim_token"])
        events = collaboration.events_path(self.workspace).read_text(encoding="utf-8")
        self.assertIn("claim.expired", events)

    def test_qa_and_security_reviews_are_independent_and_ordered(self):
        task_path = self.project / ".tasds" / "tasks" / "TASK-001.json"
        task = json.loads(task_path.read_text())
        task["security_review_required"] = True
        task_path.write_text(json.dumps(task), encoding="utf-8")
        plan, plan_path = factory.plan(self.workspace)
        plan_path = self.workspace / ".tasds-factory" / "assignment-plan.json"
        plan = factory.read(plan_path)
        row = next(x for x in plan["assignments"] if x["assignment_id"] == "P1:TASK-001")
        row.update({
            "status": "COLLAB_REVIEW",
            "assigned_agent_id": "backend-1",
            "required_review_roles": ["qa", "security"],
        })
        factory.write(plan_path, plan)
        with self.assertRaisesRegex(ValueError, "cannot approve its own work"):
            collaboration.review(self.workspace, "P1:TASK-001", "backend-1", "approve", "https://e.test/r")
        qa = collaboration.review(self.workspace, "P1:TASK-001", "qa-1", "approve", "https://e.test/qa")
        self.assertEqual(qa["status"], "COLLAB_REVIEW")
        security = collaboration.review(self.workspace, "P1:TASK-001", "security-1", "approve", "https://e.test/sec")
        self.assertEqual(security["status"], "SUCCEEDED")

    def test_rejected_review_blocks_and_human_retry_records_recovery(self):
        plan_path = self.workspace / ".tasds-factory" / "assignment-plan.json"
        plan = factory.read(plan_path)
        row = next(x for x in plan["assignments"] if x["assignment_id"] == "P1:TASK-001")
        row.update({"status": "COLLAB_REVIEW", "required_review_roles": ["qa"]})
        factory.write(plan_path, plan)
        rejected = collaboration.review(self.workspace, "P1:TASK-001", "qa-1", "reject", "https://e.test/fail", "Needs regression")
        self.assertEqual(rejected["status"], "BLOCKED_REVIEW")
        with self.assertRaisesRegex(ValueError, "Exact retry confirmation"):
            collaboration.retry(self.workspace, "P1:TASK-001", "owner", "Fixed tests", "try again")
        result = collaboration.retry(self.workspace, "P1:TASK-001", "owner", "Reviewed QA finding; new isolated attempt", "RETRY P1:TASK-001")
        self.assertEqual(result["status"], "APPROVED")
        self.assertEqual(result["retry_count"], 2)

    def test_handoff_is_audited_and_board_is_exportable(self):
        handoff = collaboration.handoff(self.workspace, "P1:TASK-001", "backend-1", "qa-1", "Implementation ready for validation", "https://e.test/change")
        self.assertEqual(handoff["to_role"], "qa")
        board = collaboration.board(self.workspace)
        self.assertEqual(len(board["assignments"]), 2)
        page = collaboration.render_board(board)
        self.assertIn("TASDS Multi-Agent Collaboration Board", page)


if __name__ == "__main__":
    unittest.main()
