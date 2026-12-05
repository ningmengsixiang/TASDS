#!/usr/bin/env python3
"""Lightweight TASDS repository/document checks; Python 3.9+, no third-party deps."""
from pathlib import Path
import re
import sys

ROOT = Path(__file__).resolve().parents[1]
REQUIRED = [
    "standards/ASDS-001.md",
    "skills/tasds/SKILL.md",
    "templates/architecture/functional-architecture.md",
    "templates/ux/ui-ux-spec.md",
    "templates/architecture/technical-architecture.md",
    "templates/data/data-model.md",
    "templates/api/api-contract.md",
    "templates/quality/security-nfr.md",
    "templates/engineering/code-review-release.md",
    "templates/acceptance/acceptance-matrix.md",
]
errors = []
for rel in REQUIRED:
    p = ROOT / rel
    if not p.is_file():
        errors.append(f"Missing required file: {rel}")
        continue
    text = p.read_text(encoding="utf-8")
    if not text.strip():
        errors.append(f"Empty required file: {rel}")
    if rel.startswith("templates/") and not text.lstrip().startswith("# "):
        errors.append(f"Template must start with a Markdown H1: {rel}")

skill = ROOT / "skills/tasds/SKILL.md"
if skill.exists():
    body = skill.read_text(encoding="utf-8")
    for mode in ("项目初始化", "已有项目规范化", "功能开发准备", "自主开发", "验收交付"):
        if mode not in body:
            errors.append(f"Skill missing mode: {mode}")

# Catch unresolved placeholder markers that accidentally look like TODOs in finalized standards.
for p in (ROOT / "standards").glob("*.md"):
    body = p.read_text(encoding="utf-8")
    if re.search(r"(?m)^<<<<<<< |^=======\s*$|^>>>>>>> ", body):
        errors.append(f"Merge conflict marker in {p.relative_to(ROOT)}")

if errors:
    print("TASDS validation: FAIL")
    print("\n".join(f"- {e}" for e in errors))
    sys.exit(1)
print(f"TASDS validation: PASS ({len(REQUIRED)} required files checked)")
