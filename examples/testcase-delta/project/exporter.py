#!/usr/bin/env python3
"""Merge model-generated testcases with an existing suite and export JSON."""

from __future__ import annotations

import argparse
import json
from pathlib import Path


def merge_cases(
    existing_suite: dict,
    generated_suite: dict,
    target_version: str | None = None,
    preserve_existing: bool = True,
) -> dict:
    """Merge existing and generated suites into an exported suite dict."""
    existing_cases = list(existing_suite.get("cases", []))
    generated_cases = list(generated_suite.get("cases", []))

    merged_by_id: dict[str, dict] = {}
    order: list[str] = []

    for case in existing_cases:
        cid = str(case.get("id", "")).strip()
        if not cid:
            continue
        merged_by_id[cid] = dict(case)
        order.append(cid)

    for case in generated_cases:
        cid = str(case.get("id", "")).strip()
        if not cid:
            continue
        if cid in merged_by_id and preserve_existing:
            continue
        if cid not in merged_by_id:
            order.append(cid)
        merged_by_id[cid] = dict(case)

    return {
        "suite_version": target_version or generated_suite.get("suite_version") or existing_suite.get("suite_version", "unknown"),
        "rules_summary": generated_suite.get("rules_summary") or existing_suite.get("rules_summary", ""),
        "cases": [merged_by_id[cid] for cid in order],
    }


def export_suite(
    existing_path: Path,
    generated_path: Path,
    output_path: Path | None = None,
    target_version: str | None = None,
    preserve_existing: bool = True,
) -> Path:
    existing_suite = json.loads(existing_path.read_text(encoding="utf-8"))
    generated_suite = json.loads(generated_path.read_text(encoding="utf-8"))
    merged = merge_cases(
        existing_suite,
        generated_suite,
        target_version=target_version,
        preserve_existing=preserve_existing,
    )
    dest = output_path if output_path is not None else existing_path
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_text(json.dumps(merged, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return dest


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Merge and export generated testcase suite.")
    parser.add_argument("--existing", required=True, help="Path to existing suite JSON.")
    parser.add_argument("--generated", required=True, help="Path to model raw output JSON.")
    parser.add_argument("--version", help="Optional target suite version override.")
    parser.add_argument("--out", help="Output path; defaults to overwriting --existing.")
    parser.add_argument(
        "--overwrite-existing",
        action="store_true",
        help="Allow generated cases with matching IDs to replace existing cases.",
    )
    args = parser.parse_args(argv)

    export_suite(
        existing_path=Path(args.existing),
        generated_path=Path(args.generated),
        output_path=Path(args.out) if args.out else None,
        target_version=args.version,
        preserve_existing=not args.overwrite_existing,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
