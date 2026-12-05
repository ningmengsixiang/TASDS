"""Tests for the static TASDS Control Center snapshot and HTML output."""
import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import control_center  # noqa: E402


TASK = {
    "task_id": "TASK-001",
    "title": "Build dashboard sample",
    "requirement_ids": ["REQ-001"],
    "owner_role": "backend",
    "depends_on": [],
    "allowed_paths": ["src/**"],
    "forbidden_paths": ["src/private/**"],
    "acceptance_criteria": ["AC-001"],
    "tests": [{"test_id": "TEST-001", "command": "python -m unittest", "required": True}],
}


class ControlCenterTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name) / "project"
        self.root.mkdir()
        (self.root / ".tasds" / "tasks").mkdir(parents=True)
        (self.root / ".tasds" / "evidence").mkdir()
        (self.root / ".tasds" / "runtime").mkdir()
        (self.root / ".tasds" / "tasks" / "TASK-001.json").write_text(
            json.dumps(TASK), encoding="utf-8"
        )
        (self.root / "project.json").write_text(json.dumps({
            "project_name": "Control Center Test",
            "description": "Dashboard fixture",
            "version": "0.2.0",
            "owner": "Test owner",
            "profile": "ai-agent"
        }), encoding="utf-8")
        (self.root / "PRD.md").write_text(
            "# PRD\n\n### REQ-001 — Sample feature\n\n"
            "- AC-001: Given a valid request, the service returns a result\n",
            encoding="utf-8",
        )
        (self.root / "architecture").mkdir()
        (self.root / "architecture" / "functional-architecture.md").write_text(
            "# Architecture\n\nThe module implements REQ-001.\n", encoding="utf-8"
        )
        (self.root / "tasks").mkdir()
        (self.root / "tasks" / "TASK-001.md").write_text(
            "# TASK-001\n\nImplements REQ-001 and AC-001.\n", encoding="utf-8"
        )
        (self.root / "tests").mkdir()
        (self.root / "tests" / "TEST-001.md").write_text(
            "# TEST-001\n\nValidates REQ-001 and AC-001.\n", encoding="utf-8"
        )
        (self.root / "acceptance").mkdir()
        (self.root / "acceptance" / "acceptance-matrix.md").write_text(
            "# Acceptance\n\nREQ-001 and AC-001.\n", encoding="utf-8"
        )

    def tearDown(self):
        self.temp.cleanup()

    def test_snapshot_maps_traceability_and_keeps_g6_manual(self):
        data = control_center.build_snapshot(self.root)
        self.assertEqual(data["project"]["name"], "Control Center Test")
        self.assertEqual([s["status"] for s in data["stages"][:4]][0], "DOCUMENTED")
        self.assertEqual(data["gates"][0]["status"], "PASS")
        self.assertEqual(data["gates"][1]["status"], "PASS")
        self.assertEqual(data["gates"][2]["status"], "PASS")
        self.assertEqual(data["stages"][-1]["code"], "G6")
        self.assertEqual(data["stages"][-1]["status"], "PENDING")
        self.assertEqual(data["summary"]["task_count"], 1)
        self.assertEqual(data["summary"]["risk"], "HIGH")

    def test_build_writes_self_contained_html_and_snapshot_json(self):
        output = self.root / "artifacts" / "control-center"
        data, html_path, json_path = control_center.build(self.root, output)
        self.assertTrue(html_path.is_file())
        self.assertTrue(json_path.is_file())
        stored = json.loads(json_path.read_text(encoding="utf-8"))
        self.assertEqual(stored, data)
        html = html_path.read_text(encoding="utf-8")
        self.assertIn("TASDS Control Center", html)
        self.assertIn("application/json", html)
        self.assertIn("taskSearch", html)
        self.assertNotIn("https://", html)

    def test_snapshot_escapes_script_termination_in_user_controlled_metadata(self):
        metadata = self.root / "project.json"
        item = json.loads(metadata.read_text(encoding="utf-8"))
        item["project_name"] = "</script><script>alert(1)</script>"
        metadata.write_text(json.dumps(item), encoding="utf-8")
        rendered = control_center.render_html(control_center.build_snapshot(self.root))
        self.assertNotIn("</script><script>alert(1)", rendered)
        self.assertIn("\\u003c/script\\u003e", rendered)

    def test_dashboard_is_read_only_and_has_no_remote_runtime_action(self):
        rendered = control_center.render_html(control_center.build_snapshot(self.root))
        self.assertIn("只读控制台", rendered)
        self.assertIn("不会调用 Agent", rendered)
        self.assertNotIn("scripts/runtime.py dispatch", rendered)
        self.assertNotIn("fetch(", rendered)


if __name__ == "__main__":
    unittest.main()
