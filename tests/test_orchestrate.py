"""Unit tests for TASDS traceability auditing."""
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import orchestrate  # noqa: E402


class TraceabilityAuditTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        (self.root / "architecture").mkdir()
        (self.root / "tasks").mkdir()
        (self.root / "tests").mkdir()
        (self.root / "acceptance").mkdir()
        (self.root / "PRD.md").write_text(
            "# PRD\n\n### REQ-001 — Create\n- 验收标准：AC-001\n\n### REQ-002 — Search\n- 验收标准：AC-002\n",
            encoding="utf-8",
        )
        (self.root / "architecture" / "design.md").write_text(
            "# Design\nREQ-001 REQ-002", encoding="utf-8"
        )
        (self.root / "tasks" / "TASK-001.md").write_text(
            "# TASK-001\nREQ-001 REQ-002", encoding="utf-8"
        )
        (self.root / "tests" / "TEST-001.md").write_text(
            "# TEST-001\nREQ-001 REQ-002", encoding="utf-8"
        )
        (self.root / "acceptance" / "acceptance.md").write_text(
            "# Acceptance\nREQ-001 REQ-002", encoding="utf-8"
        )

    def tearDown(self):
        self.temp.cleanup()

    def test_complete_links_pass_through_g3(self):
        report = orchestrate.audit_project(self.root)
        self.assertEqual(report["gates"]["G1"]["status"], "PASS")
        self.assertEqual(report["gates"]["G2"]["status"], "PASS")
        self.assertEqual(report["gates"]["G3"]["status"], "PASS")
        self.assertEqual(report["coverage"]["tests"]["ratio"], 1.0)

    def test_missing_test_link_blocks_g3(self):
        (self.root / "tests" / "TEST-001.md").write_text("# TEST-001\nREQ-001", encoding="utf-8")
        report = orchestrate.audit_project(self.root)
        self.assertEqual(report["gates"]["G1"]["status"], "PASS")
        self.assertEqual(report["gates"]["G2"]["status"], "PASS")
        self.assertEqual(report["gates"]["G3"]["status"], "BLOCKED")
        self.assertEqual(report["missing"]["tests"], ["REQ-002"])

    def test_missing_acceptance_criteria_blocks_g1(self):
        (self.root / "PRD.md").write_text(
            "# PRD\n\n### REQ-001 — Create\nNo AC\n",
            encoding="utf-8",
        )
        report = orchestrate.audit_project(self.root)
        self.assertEqual(report["gates"]["G1"]["status"], "BLOCKED")

    def test_duplicate_requirement_heading_blocks_g1(self):
        (self.root / "PRD.md").write_text(
            "# PRD\n\n### REQ-001 — A\n- 验收标准：AC-001\n\n### REQ-001 — Duplicate\n- 验收标准：AC-002\n",
            encoding="utf-8",
        )
        report = orchestrate.audit_project(self.root)
        self.assertIn("REQ-001", report["duplicate_requirement_definitions"])
        self.assertEqual(report["gates"]["G1"]["status"], "BLOCKED")

    def test_report_is_not_misclassified_as_design(self):
        report = orchestrate.audit_project(self.root)
        self.assertIn("architecture/design.md", report["documents"]["design"])
        self.assertNotIn("TRACEABILITY-AUDIT.md", report["documents"]["design"])


if __name__ == "__main__":
    unittest.main()
