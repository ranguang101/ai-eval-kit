#!/usr/bin/env python3
"""Build a prompt for the testcase-generation agent from requirement and existing suite."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path


def build_prompt(requirement_text: str, existing_suite: dict) -> str:
    existing_json = json.dumps(existing_suite, ensure_ascii=False, indent=2)
    return (
        "你是测试用例生成助手。请严格依据下面的【最新业务需求】更新【已有用例集】，"
        "输出合法 JSON（不要包含 Markdown 代码块或额外说明）。\n\n"
        "输出 JSON 格式要求：\n"
        "{\n"
        '  "suite_version": "<版本标识>",\n'
        '  "rules_summary": "<当前规则摘要>",\n'
        '  "cases": [\n'
        "    {\n"
        '      "id": "<用例ID，已有场景尽量复用原ID>",\n'
        '      "category": "<daily_limit 或 single_amount>",\n'
        '      "scenario": "<触发场景描述>",\n'
        '      "expected": "<allow 或 reject>",\n'
        '      "basis": "<预期依据>"\n'
        "    }\n"
        "  ]\n"
        "}\n\n"
        "要求：\n"
        "1. 更新受需求变更影响的已有用例预期（包括边界前/后）。\n"
        "2. 补齐新边界用例（例如刚好达到上限与超出上限 1 次）。\n"
        "3. 完整保留未变更的无关规则用例（如单次金额限制）。\n\n"
        f"【最新业务需求】\n{requirement_text.strip()}\n\n"
        f"【已有用例集】\n{existing_json}\n"
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Assemble testcase generation prompt.")
    parser.add_argument("--requirement", required=True, help="Path to requirement markdown file.")
    parser.add_argument("--existing", required=True, help="Path to existing suite JSON file.")
    parser.add_argument("--out", help="Optional output path for rendered prompt text.")
    args = parser.parse_args(argv)

    req_path = Path(args.requirement)
    existing_path = Path(args.existing)
    requirement_text = req_path.read_text(encoding="utf-8")
    existing_suite = json.loads(existing_path.read_text(encoding="utf-8"))

    rendered = build_prompt(requirement_text, existing_suite)
    if args.out:
        out_path = Path(args.out)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(rendered, encoding="utf-8")
    else:
        sys.stdout.write(rendered)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
