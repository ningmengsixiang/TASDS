#!/usr/bin/env python3
"""Generate a TASDS project documentation pack using only the Python standard library."""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any

TASDS_VERSION = "1.1.0"
ROOT = Path(__file__).resolve().parents[1]
SLUG_RE = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")

# id: (source template, destination relative to output directory, display title)
DOCS = {
    "context": ("templates/PROJECT-CONTEXT.md", "PROJECT-CONTEXT.md", "项目上下文"),
    "prd": ("templates/PRD.md", "PRD.md", "产品需求规格"),
    "task": ("templates/TASK.md", "TASK.md", "任务拆解"),
    "test": ("templates/TEST-PLAN.md", "TEST-PLAN.md", "测试计划"),
    "traceability": ("templates/TRACEABILITY-MATRIX.md", "TRACEABILITY-MATRIX.md", "需求追踪矩阵"),
    "adr": ("templates/ADR.md", "ADR.md", "架构决策记录"),
    "functional": ("templates/architecture/functional-architecture.md", "architecture/functional-architecture.md", "功能架构"),
    "ux": ("templates/ux/ui-ux-spec.md", "ux/ui-ux-spec.md", "UI/UX 设计规格"),
    "sdd": ("templates/architecture/technical-architecture.md", "architecture/technical-architecture.md", "技术架构设计"),
    "data": ("templates/data/data-model.md", "data/data-model.md", "数据模型"),
    "api": ("templates/api/api-contract.md", "api/api-contract.md", "API 契约"),
    "security": ("templates/quality/security-nfr.md", "quality/security-nfr.md", "安全与非功能需求"),
    "release": ("templates/engineering/code-review-release.md", "engineering/code-review-release.md", "代码审查与发布"),
    "acceptance": ("templates/acceptance/acceptance-matrix.md", "acceptance/acceptance-matrix.md", "验收矩阵"),
}
BASE = ["context", "prd", "task", "test", "traceability", "adr"]
PROFILES = {
    "minimal": BASE,
    "web-app": BASE + ["functional", "ux", "sdd", "data", "api", "security", "release", "acceptance"],
    "api-service": BASE + ["functional", "sdd", "data", "api", "security", "release", "acceptance"],
    "ai-agent": BASE + ["functional", "sdd", "data", "api", "security", "release", "acceptance"],
    "standard": list(DOCS),
}


def validate_config(config: Any) -> dict[str, Any]:
    if not isinstance(config, dict):
        raise ValueError("配置文件顶层必须是 JSON object。")
    for key in ("project_name", "project_slug", "version"):
        value = config.get(key)
        if not isinstance(value, str) or not value.strip():
            raise ValueError(f"缺少必填字符串字段：{key}")
    slug = config["project_slug"].strip()
    if not SLUG_RE.fullmatch(slug):
        raise ValueError("project_slug 必须为小写 kebab-case，例如 sample-project。")
    cleaned = dict(config)
    for key in ("project_name", "project_slug", "version"):
        cleaned[key] = cleaned[key].strip()
    for key in ("description", "owner", "product_type", "target_users"):
        if key in cleaned and not isinstance(cleaned[key], str):
            raise ValueError(f"{key} 必须是字符串。")
    for key in ("goals", "scope", "constraints"):
        if key in cleaned and not isinstance(cleaned[key], list):
            raise ValueError(f"{key} 必须是字符串数组。")
        if key in cleaned and not all(isinstance(item, str) for item in cleaned[key]):
            raise ValueError(f"{key} 只能包含字符串。")
    return cleaned


def _replace_context_field(text: str, label: str, value: str) -> str:
    if not value:
        return text
    pattern = re.compile(rf"(?m)^(- {re.escape(label)}：).*$")
    return pattern.sub(lambda match: match.group(1) + value, text, count=1)


def render_template(source: str, config: dict[str, Any], profile: str) -> str:
    text = source
    if text.startswith("# "):
        first, rest = text.split("\n", 1)
        metadata = (
            f"\n> 项目：{config['project_name']} · 代号：{config['project_slug']} "
            f"· 版本：{config['version']} · 文档包：{profile}\n"
        )
        text = first + metadata + rest
    if "PROJECT-CONTEXT" in text or "项目上下文" in text:
        fields = {
            "项目名称": config["project_name"],
            "项目代号": config["project_slug"],
            "版本/迭代": config["version"],
            "业务负责人": config.get("owner", ""),
            "目标用户": config.get("target_users", ""),
            "业务目标与成功指标": "；".join(config.get("goals", [])),
            "项目范围（包含）": "；".join(config.get("scope", [])),
            "技术与部署约束": "；".join(config.get("constraints", [])),
        }
        for label, value in fields.items():
            text = _replace_context_field(text, label, value)
    return text.rstrip() + "\n"


def create_project_docs(config: dict[str, Any], output_dir: Path, profile: str = "standard", force: bool = False) -> list[str]:
    config = validate_config(config)
    if profile not in PROFILES:
        raise ValueError(f"未知 profile：{profile}。可选值：{', '.join(PROFILES)}")

    output_dir = Path(output_dir).expanduser().resolve()
    selected = PROFILES[profile]
    destinations = [DOCS[doc_id][1] for doc_id in selected]
    reserved = destinations + ["DOCUMENT-INDEX.md", ".tasds-manifest.json"]
    conflicts = [str(output_dir / rel) for rel in reserved if (output_dir / rel).exists()]
    if conflicts and not force:
        raise FileExistsError(
            "输出文件已存在。为防止覆盖用户内容，默认停止；检查后可显式使用 --force。\n"
            + "\n".join(conflicts)
        )

    output_dir.mkdir(parents=True, exist_ok=True)
    project = config
    index_lines = [
        "# TASDS 项目文档索引",
        "",
        f"- 项目：{project['project_name']}",
        f"- 项目代号：{project['project_slug']}",
        f"- 版本：{project['version']}",
        f"- Profile：{profile}",
        f"- TASDS：{TASDS_VERSION}",
        "- 状态：全部为草稿，待项目负责人确认",
        "",
        "| 文档 | 路径 | 状态 |",
        "|---|---|---|",
    ]

    written: list[str] = []
    for doc_id in selected:
        source_rel, dest_rel, title = DOCS[doc_id]
        source_path = ROOT / source_rel
        if not source_path.is_file():
            raise FileNotFoundError(f"找不到模板：{source_rel}")
        raw = source_path.read_text(encoding="utf-8")
        rendered = render_template(raw, project, profile)
        target = output_dir / dest_rel
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(rendered, encoding="utf-8", newline="\n")
        written.append(dest_rel)
        index_lines.append(f"| {title} | [{dest_rel}]({dest_rel}) | 草稿 |")

    index_lines += [
        "",
        "## 使用说明",
        "",
        "本目录由 TASDS 文档生成器初始化。文档内容尚未完成评审，不构成需求批准、架构批准或发布许可。",
        "请按 ASDS-001 的 G0-G6 门禁补齐内容，并维护 REQ → Design/ADR → TASK → Code/PR → TEST → Acceptance 追踪链。",
        "",
    ]
    (output_dir / "DOCUMENT-INDEX.md").write_text("\n".join(index_lines), encoding="utf-8", newline="\n")
    written.append("DOCUMENT-INDEX.md")

    manifest = {
        "tasds_version": TASDS_VERSION,
        "profile": profile,
        "project": project,
        "files": written + [".tasds-manifest.json"],
    }
    (output_dir / ".tasds-manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
        newline="\n",
    )
    return written + [".tasds-manifest.json"]


def main() -> int:
    parser = argparse.ArgumentParser(description="Generate a TASDS project documentation pack.")
    parser.add_argument("--config", required=True, help="项目 JSON 配置文件")
    parser.add_argument("--output", default="docs/tasds", help="输出目录，默认 docs/tasds")
    parser.add_argument("--profile", choices=sorted(PROFILES), help="覆盖配置/默认 profile")
    parser.add_argument("--force", action="store_true", help="允许覆盖本次生成清单中的同名文件")
    args = parser.parse_args()

    config_path = Path(args.config).expanduser().resolve()
    if not config_path.is_file():
        print(f"配置文件不存在：{config_path}", file=sys.stderr)
        return 2
    try:
        config = json.loads(config_path.read_text(encoding="utf-8"))
        profile = args.profile or config.get("profile") or "standard"
        files = create_project_docs(config, Path(args.output), profile, args.force)
    except (OSError, json.JSONDecodeError, ValueError) as exc:
        print(f"TASDS 文档生成失败：{exc}", file=sys.stderr)
        return 1

    print(f"TASDS 文档包生成成功：{Path(args.output).resolve()}")
    print(f"Profile：{profile}；文件数：{len(files)}")
    print("下一步：补齐 TBD，评审项目上下文与 PRD，并按 G0-G3 完成开发准备。")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
