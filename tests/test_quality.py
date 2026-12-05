"""Tests for TASDS quality scoring, telemetry aggregation and repair plans."""
import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import quality  # noqa: E402


TASK = {
    "task_id": "TASK-001", "title": "Quality fixture",
    "requirement_ids": ["REQ-001"], "owner_role": "backend",
    "depends_on": [], "allowed_paths": ["src/**"], "forbidden_paths": ["src/private/**"],
    "acceptance_criteria": ["AC-001"],
    "tests": [{"test_id": "TEST-001", "command": "pytest", "required": True}],
}


class QualityTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        (self.root / ".tasds" / "tasks").mkdir(parents=True)
        (self.root / ".tasds" / "evidence").mkdir(parents=True)
        (self.root / ".tasds" / "runtime").mkdir(parents=True)
        (self.root / ".tasds" / "tasks" / "TASK-001.json").write_text(
            json.dumps(TASK), encoding="utf-8"
        )

    def tearDown(self):
        self.temp.cleanup()

    def evidence(self, **overrides):
        item = {
            "task_id": "TASK-001", "branch": "tasds/TASK-001",
            "commit_sha": "abcdef1234567", "changed_files": ["src/a.py"],
            "review": {
                "status": "approved", "reviewer": "reviewer-2",
                "evidence_uri": "https://example.test/review/1", "findings": [],
            },
            "test_runs": [{
                "test_id": "TEST-001", "status": "passed",
                "evidence_uri": "https://example.test/test/1",
            }],
            "acceptance": [{
                "criterion_id": "AC-001", "status": "passed",
                "evidence_uri": "https://example.test/ac/1",
            }],
            "telemetry": {
                "provider": "example", "model": "example-model",
                "prompt_tokens": 100, "completion_tokens": 50, "total_tokens": 150,
                "cost_usd": 0.0025, "duration_ms": 800,
            },
        }
        item.update(overrides)
        (self.root / ".tasds" / "evidence" / "TASK-001.json").write_text(
            json.dumps(item), encoding="utf-8"
        )

    def test_complete_evidence_scores_100_and_low_risk(self):
        self.evidence()
        report = quality.build_report(self.root)
        self.assertEqual(report["overall_evidence_maturity_score"], 100)
        self.assertEqual(report["project_risk"], "LOW")
        self.assertEqual(report["gates"]["G4"], "PASS")
        self.assertEqual(report["gates"]["G5"], "PASS")

    def test_missing_evidence_is_high_risk_and_creates_repairs(self):
        report = quality.build_report(self.root)
        self.assertEqual(report["project_risk"], "HIGH")
        self.assertEqual(report["tasks"][0]["score"], 0)
        self.assertGreater(len(report["repair_items"]), 0)

    def test_telemetry_is_summed_from_evidence(self):
        self.evidence()
        report = quality.build_report(self.root)
        self.assertEqual(report["telemetry"]["total_tokens"], 150)
        self.assertEqual(report["telemetry"]["prompt_tokens"], 100)
        self.assertEqual(report["telemetry"]["cost_usd"], 0.0025)
        self.assertEqual(report["telemetry"]["reported_tasks"], 1)

    def test_missing_telemetry_is_unknown_not_zero(self):
        self.evidence(telemetry=None)
        report = quality.build_report(self.root)
        self.assertIsNone(report["telemetry"]["total_tokens"])
        self.assertIsNone(report["telemetry"]["cost_usd"])
        self.assertIsNone(report["telemetry"]["model_duration_ms"])
        self.assertIn("未提供", quality.render_markdown(report))

    def test_event_log_counts_valid_and_marks_malformed_lines(self):
        event_path = self.root / ".tasds" / "runtime" / "events.jsonl"
        event_path.write_text(
            '{"event_type":"task.started","task_id":"TASK-001"}\n'
            '{"event_type":"task.completed","task_id":"TASK-001"}\n'
            '{not-json}\n',
            encoding="utf-8",
        )
        events, malformed = quality.load_events(event_path)
        self.assertEqual(len(events), 2)
        self.assertEqual(malformed, [3])

    def test_scope_violation_is_critical_risk(self):
        task = TASK
        evidence = self.evidence(changed_files=["src/private/key.txt"])
        report = quality.build_report(self.root)
        self.assertEqual(report["project_risk"], "CRITICAL")
        self.assertTrue(any(item["severity"] == "CRITICAL" for item in report["repair_items"]))

    def test_repair_rendering_is_non_destructive(self):
        report = quality.build_report(self.root)
        text = quality.render_repair_plan(report)
        self.assertIn("不会自动修改 TASK 合同或代码", text)
        self.assertIn("负责人确认", text)


if __name__ == "__main__":
    unittest.main()
