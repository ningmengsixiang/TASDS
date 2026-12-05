"""Unit tests for TASDS execution planning and evidence audits."""
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import engine  # noqa: E402


def make_task(task_id="TASK-001", depends=None, allowed=None):
    return {
        "task_id": task_id,
        "title": task_id + " task",
        "requirement_ids": ["REQ-001"],
        "owner_role": "backend",
        "depends_on": depends or [],
        "allowed_paths": allowed or ["src/module/**", "tests/module/**"],
        "forbidden_paths": ["src/module/secrets/**"],
        "acceptance_criteria": ["AC-001"],
        "tests": [{"test_id": "TEST-001", "command": "pytest tests/module", "required": True}],
    }


class EngineTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        (self.root / ".tasds" / "tasks").mkdir(parents=True)
        (self.root / ".tasds" / "evidence").mkdir(parents=True)

    def tearDown(self):
        self.temp.cleanup()

    def test_dependency_plan_creates_waves(self):
        tasks = [make_task("TASK-001"), make_task("TASK-002", ["TASK-001"]), make_task("TASK-003")]
        plan = engine.build_plan(tasks)
        self.assertEqual(plan["parallel_waves"], [["TASK-001", "TASK-003"], ["TASK-002"]])

    def test_missing_dependency_is_rejected(self):
        with self.assertRaises(ValueError):
            engine.build_plan([make_task("TASK-001", ["TASK-099"])])

    def test_dependency_cycle_is_rejected(self):
        with self.assertRaises(ValueError):
            engine.build_plan([
                make_task("TASK-001", ["TASK-002"]),
                make_task("TASK-002", ["TASK-001"])
            ])

    def test_path_scope_rejects_outside_and_forbidden_files(self):
        task = make_task()
        problems = engine.path_violations(task, ["src/module/a.py", "src/outside/a.py", "src/module/secrets/key.txt", "../escape"])
        self.assertEqual(len(problems), 3)

    def test_valid_contract_loads_from_directory(self):
        task = make_task()
        path = self.root / ".tasds" / "tasks" / "TASK-001.json"
        import json
        path.write_text(json.dumps(task), encoding="utf-8")
        self.assertEqual(engine.load_tasks(self.root)[0]["task_id"], "TASK-001")

    def _write_evidence(self, changed=None, review_status="approved", test_status="passed"):
        task = make_task()
        import json
        (self.root / ".tasds" / "tasks" / "TASK-001.json").write_text(json.dumps(task), encoding="utf-8")
        evidence = {
            "task_id": "TASK-001",
            "branch": "feat/task-001",
            "commit_sha": "abcdef1234567",
            "changed_files": changed or ["src/module/a.py", "tests/module/test_a.py"],
            "review": {"status": review_status, "reviewer": "reviewer-1", "evidence_uri": "https://example.test/review/1", "findings": []},
            "test_runs": [{"test_id": "TEST-001", "status": test_status, "evidence_uri": "https://example.test/test/1"}],
            "acceptance": [{"criterion_id": "AC-001", "status": "passed", "evidence_uri": "https://example.test/acceptance/1"}]
        }
        (self.root / ".tasds" / "evidence" / "TASK-001.json").write_text(json.dumps(evidence), encoding="utf-8")

    def test_complete_evidence_passes_g4_and_g5(self):
        self._write_evidence()
        report = engine.audit_evidence(self.root, engine.load_tasks(self.root))
        self.assertEqual(report["G4"]["status"], "PASS")
        self.assertEqual(report["G5"]["status"], "PASS")

    def test_test_failure_blocks_g5_but_not_g4(self):
        self._write_evidence(test_status="failed")
        report = engine.audit_evidence(self.root, engine.load_tasks(self.root))
        self.assertEqual(report["G4"]["status"], "PASS")
        self.assertEqual(report["G5"]["status"], "BLOCKED")

    def test_out_of_scope_change_blocks_g4(self):
        self._write_evidence(changed=["src/other/changed.py"])
        report = engine.audit_evidence(self.root, engine.load_tasks(self.root))
        self.assertEqual(report["G4"]["status"], "BLOCKED")


if __name__ == "__main__":
    unittest.main()
