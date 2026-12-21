#!/usr/bin/env python3
"""Audit Antigravity session transcripts, isolation, SHA256SUMS, and token split.

Separates tester usage (main window + helper subagents + independent reviewer)
from Target SUT subagent usage, verifies read_file scope compliance, verifies
physical temporal isolation of independent review, and re-hashes SHA256SUMS.txt.

Pure Python standard library (Python 3.11+, cross-platform).
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from datetime import datetime
from pathlib import Path
from typing import Any, Iterable

UUID_RE = re.compile(
    r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}", re.IGNORECASE
)


def default_brain_dir() -> Path:
    return Path.home() / ".gemini" / "antigravity" / "brain"


def normalize_path(raw: str) -> str:
    cleaned = raw.strip().strip('"').replace("\\", "/")
    cleaned = re.sub(r"/+", "/", cleaned)
    return cleaned.lower()


def parse_ts(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None


def union_seconds(intervals: list[tuple[datetime, datetime]]) -> float:
    clean = sorted((s, e) for s, e in intervals if s and e and e >= s)
    if not clean:
        return 0.0
    merged = [clean[0]]
    for s, e in clean[1:]:
        if s <= merged[-1][1]:
            merged[-1] = (merged[-1][0], max(merged[-1][1], e))
        else:
            merged.append((s, e))
    return sum((e - s).total_seconds() for s, e in merged)


def peak_concurrency(intervals: list[tuple[datetime, datetime]]) -> int:
    events: list[tuple[datetime, int]] = []
    for s, e in intervals:
        if s and e and e >= s:
            events.append((s, 1))
            events.append((e, -1))
    events.sort(key=lambda item: (item[0], item[1]))
    cur = peak = 0
    for _, delta in events:
        cur += delta
        peak = max(peak, cur)
    return peak


def _read_jsonl_tolerant(path: Path) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            obj = json.loads(line)
            if isinstance(obj, dict):
                rows.append(obj)
        except json.JSONDecodeError:
            continue
    return rows


def parse_transcript(
    conv_id: str,
    brain_dir: Path,
    start_marker: str | None = None,
    ignore_ids: set[str] | None = None,
) -> dict[str, Any]:
    path = brain_dir / conv_id / ".system_generated" / "logs" / "transcript.jsonl"
    if not path.exists():
        raise FileNotFoundError(f"Transcript not found: {path}")

    raw_rows = _read_jsonl_tolerant(path)
    lines: list[dict[str, Any]] = []
    started = start_marker is None
    for row in raw_rows:
        if not started and start_marker and start_marker in str(row.get("content") or ""):
            started = True
        if started:
            lines.append(row)

    models = sorted({str(r["model"]) for r in lines if r.get("model")})
    in_tok = sum(int(r.get("input_tokens") or 0) for r in lines)
    cache_tok = sum(int(r.get("cache_read_tokens") or 0) for r in lines)
    out_tok = sum(int(r.get("output_tokens") or 0) for r in lines)

    times = [parse_ts(r.get("created_at")) for r in lines]
    valid_times = [t for t in times if t is not None]
    start_dt, end_dt = (min(valid_times), max(valid_times)) if valid_times else (None, None)
    wall_sec = (end_dt - start_dt).total_seconds() if (start_dt and end_dt) else 0.0

    sub_calls: list[dict[str, Any]] = []
    sub_ids: list[str] = []
    reads: list[tuple[str | None, str]] = []
    writes: list[tuple[str | None, str]] = []
    ignored = {conv_id.lower()} | {x.lower() for x in (ignore_ids or set())}

    for row in lines:
        ts = row.get("created_at")
        for tc in row.get("tool_calls") or []:
            name = tc.get("name")
            args = tc.get("args") or {}
            if name == "read_file":
                reads.append((ts, str(args.get("Path") or "").strip('"')))
            elif name in ("write_file", "edit_file"):
                writes.append((ts, str(args.get("Path") or "").strip('"')))
            elif name == "invoke_subagent":
                sub_calls.append(
                    {
                        "step": row.get("step_index"),
                        "ts": ts,
                        "role": str(args.get("Role") or "").strip('"'),
                        "type": str(args.get("TypeName") or "").strip('"'),
                        "model": str(args.get("Model") or "").strip('"'),
                    }
                )
        txt = str(row.get("content") or "")
        for match in UUID_RE.findall(txt):
            ml = match.lower()
            if ml in ignored:
                continue
            sub_log = brain_dir / match / ".system_generated" / "logs" / "transcript.jsonl"
            if sub_log.exists() and match not in sub_ids:
                sub_ids.append(match)

    first_text = " ".join(str(r.get("content") or "")[:400] for r in lines[:5])

    return {
        "id": conv_id,
        "steps": len(lines),
        "models": models,
        "start": start_dt.isoformat() if start_dt else None,
        "end": end_dt.isoformat() if end_dt else None,
        "wall_sec": round(wall_sec, 1),
        "input_tokens": in_tok,
        "cache_read_tokens": cache_tok,
        "output_tokens": out_tok,
        "sub_calls": sub_calls,
        "sub_ids": sub_ids,
        "reads": reads,
        "writes": writes,
        "first_text": first_text,
    }


def classify_subagent(role_hint: str, first_text: str) -> str:
    rh = role_hint.lower()
    comb = f"{role_hint} {first_text}".lower()
    if (
        "reviewer" in rh
        or "independent quality reviewer" in rh
        or "独立质量复核" in rh
        or "独立复核" in rh
    ):
        return "independent_reviewer"
    if "researcher" in rh or "调研" in rh:
        return "tester_helper"
    if "target sut" in rh or "sut" in rh or "untrusted_diff_content" in comb:
        return "target_sut"
    if "独立质量复核" in comb:
        return "independent_reviewer"
    return "tester_helper"


def verify_sha256sums(output_dir: Path) -> dict[str, Any]:
    sums_path = output_dir / "SHA256SUMS.txt"
    if not sums_path.exists():
        return {"present": False, "ok": 0, "fail": 0, "failed_entries": []}

    ok_cnt = 0
    failed_entries: list[str] = []
    for raw_line in sums_path.read_text(encoding="utf-8", errors="replace").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        parts = re.split(r"\s+", line, maxsplit=1)
        if len(parts) != 2 or len(parts[0]) != 64:
            continue
        expected_hash = parts[0].lower()
        rel = parts[1].strip().lstrip("*").replace("\\", "/")
        candidate = output_dir / rel
        if not candidate.exists():
            candidate = Path(rel)
        if candidate.exists() and candidate.is_file():
            actual_hash = hashlib.sha256(candidate.read_bytes()).hexdigest().lower()
            if actual_hash == expected_hash:
                ok_cnt += 1
            else:
                failed_entries.append(rel)
        else:
            failed_entries.append(rel)
    return {
        "present": True,
        "ok": ok_cnt,
        "fail": len(failed_entries),
        "failed_entries": failed_entries,
    }


def _sum_bucket(
    items: list[dict[str, Any]],
    input_price_per_m: float | None,
    output_price_per_m: float | None,
) -> dict[str, Any]:
    in_tok = sum(x["input_tokens"] for x in items)
    cache_tok = sum(x["cache_read_tokens"] for x in items)
    out_tok = sum(x["output_tokens"] for x in items)
    bucket: dict[str, Any] = {
        "count": len(items),
        "steps": sum(x["steps"] for x in items),
        "cum_sec": round(sum(x["wall_sec"] for x in items), 1),
        "input_tokens": in_tok,
        "cache_read_tokens": cache_tok,
        "output_tokens": out_tok,
        "non_cache_tokens": in_tok + out_tok,
        "incl_cache_tokens": in_tok + cache_tok + out_tok,
    }
    if input_price_per_m is not None and output_price_per_m is not None:
        est_usd = (in_tok / 1_000_000.0) * input_price_per_m + (
            out_tok / 1_000_000.0
        ) * output_price_per_m
        bucket["est_non_cache_usd"] = round(est_usd, 4)
    return bucket


def audit_session(
    conv_id: str,
    brain_dir: Path,
    allowed_dirs: list[Path],
    output_dir: Path | None = None,
    start_marker: str | None = None,
    ignore_ids: set[str] | None = None,
    input_price_per_m: float | None = 1.5,
    output_price_per_m: float | None = 7.5,
) -> dict[str, Any]:
    main = parse_transcript(
        conv_id=conv_id,
        brain_dir=brain_dir,
        start_marker=start_marker,
        ignore_ids=ignore_ids,
    )

    sub_infos: list[tuple[str, str, dict[str, Any]]] = []
    for sid in main["sub_ids"]:
        si = parse_transcript(conv_id=sid, brain_dir=brain_dir, ignore_ids=ignore_ids)
        sub_infos.append((si.get("start") or "", sid, si))
    sub_infos.sort(key=lambda item: item[0])

    subs_detail: dict[str, dict[str, Any]] = {}
    for idx, (_, sid, si) in enumerate(sub_infos):
        role = main["sub_calls"][idx]["role"] if idx < len(main["sub_calls"]) else f"sub_{idx}"
        si["role"] = role
        si["category"] = classify_subagent(role, si.get("first_text", ""))
        subs_detail[sid] = si

    allowed_prefixes = [normalize_path(str(p.resolve())).rstrip("/") + "/" for p in allowed_dirs]
    total_reads = 0
    bad_reads: list[dict[str, str | None]] = []
    for who, conv in [("main", main)] + list(subs_detail.items()):
        for ts, raw_p in conv["reads"]:
            total_reads += 1
            norm = normalize_path(raw_p)
            if allowed_prefixes and norm and not any(norm.startswith(pref) for pref in allowed_prefixes):
                bad_reads.append({"session": who, "ts": ts, "path": norm})

    helpers = [s for s in subs_detail.values() if s["category"] == "tester_helper"]
    reviewers = [s for s in subs_detail.values() if s["category"] == "independent_reviewer"]
    suts = [s for s in subs_detail.values() if s["category"] == "target_sut"]
    all_subs = list(subs_detail.values())

    sub_intervals = [
        (parse_ts(s["start"]), parse_ts(s["end"]))
        for s in all_subs
        if parse_ts(s["start"]) and parse_ts(s["end"])
    ]
    all_models = sorted(set(main["models"] + [m for s in all_subs for m in s["models"]]))

    # Independent review physical temporal isolation check
    reviewer_read_primary = False
    for r in reviewers:
        for _, rp in r["reads"]:
            if "primary-assessment" in normalize_path(rp):
                reviewer_read_primary = True

    review_writes: list[str] = []
    primary_writes: list[str] = []
    key_writes: list[dict[str, str | None]] = []
    for who, conv in [("main", main)] + list(subs_detail.items()):
        for ts, wp in conv["writes"]:
            norm_w = normalize_path(wp)
            if any(
                k in norm_w
                for k in (
                    "01-plan",
                    "runs-index",
                    "review-independent",
                    "primary-assessment",
                    "final-decision",
                    "04-report",
                    "report.md",
                    "sha256sums",
                )
            ):
                key_writes.append({"session": who, "ts": ts, "path": wp})
            if "review-independent" in norm_w and ts:
                review_writes.append(ts)
            if "primary-assessment" in norm_w and ts:
                primary_writes.append(ts)

    first_review_ts = min(review_writes) if review_writes else None
    first_primary_ts = min(primary_writes) if primary_writes else None
    review_before_primary: bool | None = None
    if first_review_ts and first_primary_ts:
        dt_r = parse_ts(first_review_ts)
        dt_p = parse_ts(first_primary_ts)
        if dt_r and dt_p:
            review_before_primary = dt_r < dt_p

    sha_info: dict[str, Any] = {"present": False, "ok": 0, "fail": 0, "failed_entries": []}
    output_file_count: int | None = None
    if output_dir is not None and output_dir.exists():
        sha_info = verify_sha256sums(output_dir)
        output_file_count = sum(1 for p in output_dir.rglob("*") if p.is_file())

    violations: list[str] = []
    if len(all_models) > 1:
        violations.append(f"multiple_models_detected: {all_models}")
    if bad_reads:
        violations.append(f"out_of_scope_reads: {len(bad_reads)}")
    if sha_info["present"] and sha_info["fail"] > 0:
        violations.append(f"sha256sums_failed: {sha_info['fail']}")
    if reviewer_read_primary:
        violations.append("independent_reviewer_read_primary_assessment")
    if review_before_primary is False:
        violations.append("review_independent_not_strictly_before_primary_assessment")

    return {
        "schema_version": "1.0",
        "audit_passed": len(violations) == 0,
        "violations": violations,
        "main_id": conv_id,
        "all_models": all_models,
        "start": main["start"],
        "end": main["end"],
        "delivery_wall_sec": main["wall_sec"],
        "subagent_total_count": len(all_subs),
        "peak_subagent_concurrency": peak_concurrency(sub_intervals),
        "subagent_union_sec": round(union_seconds(sub_intervals), 1),
        "buckets": {
            "main_window": _sum_bucket([main], input_price_per_m, output_price_per_m),
            "tester_helpers": _sum_bucket(helpers, input_price_per_m, output_price_per_m),
            "independent_reviewer": _sum_bucket(reviewers, input_price_per_m, output_price_per_m),
            "tester_total_excl_sut": _sum_bucket(
                [main] + helpers + reviewers, input_price_per_m, output_price_per_m
            ),
            "target_sut_total": _sum_bucket(suts, input_price_per_m, output_price_per_m),
            "grand_total_all_sessions": _sum_bucket(
                [main] + all_subs, input_price_per_m, output_price_per_m
            ),
        },
        "compliance": {
            "allowed_dirs": [str(p.resolve()) for p in allowed_dirs],
            "total_read_file": total_reads,
            "out_of_scope_reads": len(bad_reads),
            "bad_reads_sample": bad_reads[:10],
            "output_file_count": output_file_count,
            "sha256sums": sha_info,
            "independent_review_isolation": {
                "reviewer_count": len(reviewers),
                "reviewer_ids": [r["id"] for r in reviewers],
                "reviewer_read_primary": reviewer_read_primary,
                "first_review_written_at": first_review_ts,
                "first_primary_written_at": first_primary_ts,
                "review_strictly_before_primary": review_before_primary,
            },
        },
        "key_writes": sorted(key_writes, key=lambda item: item.get("ts") or ""),
        "subagents": [
            {
                "id": sid,
                "role": s["role"],
                "category": s["category"],
                "start": s["start"],
                "end": s["end"],
                "wall_sec": s["wall_sec"],
                "steps": s["steps"],
                "models": s["models"],
                "non_cache_tokens": s["input_tokens"] + s["output_tokens"],
                "incl_cache_tokens": s["input_tokens"] + s["cache_read_tokens"] + s["output_tokens"],
            }
            for sid, s in subs_detail.items()
        ],
    }


def _build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        description="Audit Antigravity session transcript, isolation, SHA256SUMS, and token split."
    )
    p.add_argument("--conv-id", required=True, help="Main window conversation UUID.")
    p.add_argument(
        "--brain-dir",
        type=Path,
        default=default_brain_dir(),
        help="Antigravity brain root directory (default: ~/.gemini/antigravity/brain).",
    )
    p.add_argument(
        "--allowed-dir",
        type=Path,
        action="append",
        default=[],
        help="Authorized read directory prefix (repeatable). If omitted, read-scope check is skipped.",
    )
    p.add_argument(
        "--output-dir",
        type=Path,
        help="Group output directory containing SHA256SUMS.txt.",
    )
    p.add_argument(
        "--start-marker",
        help="Optional substring in transcript content marking the start of the formal run.",
    )
    p.add_argument(
        "--ignore-id",
        action="append",
        default=[],
        help="Conversation UUID to ignore when discovering subagents (e.g. organizer window ID).",
    )
    p.add_argument(
        "--input-price",
        type=float,
        default=1.5,
        help="Non-cache input token price in USD per 1M tokens (default: 1.5).",
    )
    p.add_argument(
        "--output-price",
        type=float,
        default=7.5,
        help="Output token price in USD per 1M tokens (default: 7.5).",
    )
    p.add_argument(
        "--no-price",
        action="store_true",
        help="Omit USD cost estimation from output.",
    )
    p.add_argument(
        "--out",
        type=Path,
        help="Write full JSON audit report to this path (refuses overwrite unless --force).",
    )
    p.add_argument(
        "--force",
        action="store_true",
        help="Allow overwriting --out if it already exists.",
    )
    return p


def main(argv: Iterable[str] | None = None) -> int:
    args = _build_parser().parse_args(list(argv) if argv is not None else None)
    try:
        if args.out and args.out.exists() and not args.force:
            print(f"ERROR: Output path already exists (use --force): {args.out}", file=sys.stderr)
            return 2

        in_price = None if args.no_price else args.input_price
        out_price = None if args.no_price else args.output_price

        report = audit_session(
            conv_id=args.conv_id,
            brain_dir=args.brain_dir,
            allowed_dirs=args.allowed_dir,
            output_dir=args.output_dir,
            start_marker=args.start_marker,
            ignore_ids=set(args.ignore_id),
            input_price_per_m=in_price,
            output_price_per_m=out_price,
        )

        if args.out:
            args.out.parent.mkdir(parents=True, exist_ok=True)
            args.out.write_text(
                json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
            )

        print(json.dumps(report, ensure_ascii=False, indent=2))
        return 0 if report["audit_passed"] else 1
    except (FileNotFoundError, ValueError, json.JSONDecodeError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
