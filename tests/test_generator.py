"""Unit tests for the TASDS documentation generator (stdlib unittest)."""
import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import generate  # noqa: E402


class GeneratorTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.output = Path(self.temp.name) / "docs"
        self.config = {
            "project_name": "示例项目",
            "project_slug": "sample-project",
            "version": "0.1.0",
            "owner": "产品负责人",
            "target_users": "内部运营人员",
            "goals": ["缩短处理时间"],
            "scope": ["工单创建与查询"],
            "profile": "web-app",
        }

    def tearDown(self):
        self.temp.cleanup()

    def test_web_app_profile_writes_manifest_and_context(self):
        files = generate.create_project_docs(self.config, self.output, "web-app")
        self.assertIn("PRD.md", files)
        self.assertIn("ux/ui-ux-spec.md", files)
        self.assertTrue((self.output / ".tasds-manifest.json").is_file())
        context = (self.output / "PROJECT-CONTEXT.md").read_text(encoding="utf-8")
        self.assertIn("示例项目", context)
        self.assertIn("sample-project", context)
        manifest = json.loads((self.output / ".tasds-manifest.json").read_text(encoding="utf-8"))
        self.assertEqual(manifest["profile"], "web-app")

    def test_existing_output_is_not_overwritten_by_default(self):
        generate.create_project_docs(self.config, self.output, "minimal")
        original = (self.output / "PRD.md").read_text(encoding="utf-8")
        with self.assertRaises(FileExistsError):
            generate.create_project_docs(self.config, self.output, "minimal")
        self.assertEqual((self.output / "PRD.md").read_text(encoding="utf-8"), original)

    def test_force_overwrites_only_selected_files_and_keeps_unrelated_files(self):
        generate.create_project_docs(self.config, self.output, "minimal")
        extra = self.output / "my-notes.md"
        extra.write_text("keep", encoding="utf-8")
        updated = dict(self.config, project_name="更新后的项目")
        generate.create_project_docs(updated, self.output, "minimal", force=True)
        self.assertIn("更新后的项目", (self.output / "PROJECT-CONTEXT.md").read_text(encoding="utf-8"))
        self.assertEqual(extra.read_text(encoding="utf-8"), "keep")

    def test_invalid_slug_is_rejected(self):
        invalid = dict(self.config, project_slug="../unsafe")
        with self.assertRaises(ValueError):
            generate.create_project_docs(invalid, self.output, "minimal")

    def test_unknown_profile_is_rejected(self):
        with self.assertRaises(ValueError):
            generate.create_project_docs(self.config, self.output, ["not-a-profile"])

    def test_api_profile_does_not_create_ui_template(self):
        files = generate.create_project_docs(self.config, self.output, "api-service")
        self.assertNotIn("ux/ui-ux-spec.md", files)
        self.assertTrue((self.output / "api/api-contract.md").is_file())


if __name__ == "__main__":
    unittest.main()
