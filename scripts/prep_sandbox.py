#!/usr/bin/env python3
"""Prepare and verify read-only target sandboxes for AI Eval Kit P01 runs.

Pure Python standard library (Python 3.11+, cross-platform).
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import stat
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterable

DEFAULT_EXCLUDED_DIRS = {
    ".git",
    "tests",
    "test",
    "__pycache__",
    ".pytest_cache",
    ".mypy_cache",
    ".ruff_cache",
    ".venv",
    "venv",
    "node_modules",
    ".claude",
    ".construction-runs",
    "archive",
    "reports",
    "dist",
    "build",
}

DEFAULT_EXCLUDED_SUFFIXES = {".pyc", ".pyo"}


def _force_remove_readonly(func, path, _exc_info) -> None:
    try:
        os.chmod(path, stat.S_IWRITE | stat.S_IREAD)
        func(path)
    except OSError:
        raise


def compute_tree_manifest(root: Path) -> dict:
    """Return deterministic per-file and aggregate SHA-256 manifest for root."""
    files: dict[str, dict[str, object]] = {}
    agg = hashlib.sha256()
    for p in sorted(root.rglob("*"), key=lambda x: x.relative_to(root).as_posix()):
        if p.is_file():
            rel = p.relative_to(root).as_posix()
            data = p.read_bytes()
            digest = hashlib.sha256(data).hexdigest()
            files[rel] = {"sha256": digest, "size": len(data)}
            agg.update(rel.encode("utf-8"))
            agg.update(b"\0")
            agg.update(bytes.fromhex(digest))
    return {
        "file_count": len(files),
        "tree_sha256": agg.hexdigest(),
        "files": files,
    }


def set_tree_readonly(root: Path) -> int:
    """Mark all files under root as read-only. Returns modified file count."""
    count = 0
    for p in root.rglob("*"):
        if p.is_file():
            mode = p.stat().st_mode
            os.chmod(p, mode & ~stat.S_IWUSR & ~stat.S_IWGRP & ~stat.S_IWOTH)
            count += 1
    return count


def prepare_sandbox(
    source: Path,
    dest: Path,
    excluded_dirs: set[str],
    excluded_suffixes: set[str],
    readonly: bool = False,
    force: bool = False,
    manifest_path: Path | None = None,
) -> dict:
    source = source.resolve()
    dest = dest.resolve()

    if not source.exists() or not source.is_dir():
        raise FileNotFoundError(f"Source directory does not exist: {source}")
    if dest == source or source in dest.parents or dest in source.parents:
        raise ValueError(f"Refusing overlapping source ({source}) and dest ({dest})")

    if dest.exists():
        if any(dest.iterdir()):
            if not force:
                raise FileExistsError(
                    f"Destination directory is not empty (use --force to replace): {dest}"
                )
            shutil.rmtree(dest, onerror=_force_remove_readonly)
        else:
            dest.rmdir()

    def _ignore(dirpath: str, names: list[str]) -> set[str]:
        ignored: set[str] = set()
        for name in names:
            full = Path(dirpath) / name
            if full.is_dir():
                if name in excluded_dirs:
                    ignored.add(name)
            else:
                if full.suffix.lower() in excluded_suffixes:
                    ignored.add(name)
        return ignored

    shutil.copytree(source, dest, ignore=_ignore, symlinks=False)
    manifest = compute_tree_manifest(dest)
    readonly_count = set_tree_readonly(dest) if readonly else 0

    record = {
        "schema_version": "1.0",
        "created_at": datetime.now(timezone.utc).isoformat(),
        "source_path": str(source),
        "dest_path": str(dest),
        "excluded_dirs": sorted(excluded_dirs),
        "readonly_applied": readonly,
        "readonly_file_count": readonly_count,
        **manifest,
    }
    if manifest_path is not None:
        manifest_path.parent.mkdir(parents=True, exist_ok=True)
        manifest_path.write_text(
            json.dumps(record, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )
    return record


def verify_sandbox(dest: Path, manifest_path: Path) -> dict:
    dest = dest.resolve()
    if not dest.exists() or not dest.is_dir():
        raise FileNotFoundError(f"Sandbox directory does not exist: {dest}")
    if not manifest_path.exists():
        raise FileNotFoundError(f"Manifest file does not exist: {manifest_path}")

    expected = json.loads(manifest_path.read_text(encoding="utf-8"))
    actual = compute_tree_manifest(dest)

    exp_files: dict = expected.get("files", {})
    act_files: dict = actual["files"]

    missing = sorted(set(exp_files) - set(act_files))
    added = sorted(set(act_files) - set(exp_files))
    modified = sorted(
        k
        for k in (set(exp_files) & set(act_files))
        if exp_files[k].get("sha256") != act_files[k].get("sha256")
    )

    ok = (
        not missing
        and not added
        and not modified
        and expected.get("tree_sha256") == actual["tree_sha256"]
    )
    return {
        "ok": ok,
        "dest_path": str(dest),
        "expected_file_count": expected.get("file_count"),
        "actual_file_count": actual["file_count"],
        "expected_tree_sha256": expected.get("tree_sha256"),
        "actual_tree_sha256": actual["tree_sha256"],
        "missing_files": missing,
        "added_files": added,
        "modified_files": modified,
    }


def _build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        description="Prepare or verify a stripped read-only target sandbox for AI Eval Kit."
    )
    p.add_argument("--source", type=Path, help="Source repository directory (prepare mode).")
    p.add_argument("--dest", type=Path, required=True, help="Target sandbox directory.")
    p.add_argument(
        "--manifest",
        type=Path,
        help="Path to write (prepare mode) or read (verify mode) sandbox-manifest.json.",
    )
    p.add_argument(
        "--verify",
        action="store_true",
        help="Verify that --dest still matches --manifest byte-for-byte.",
    )
    p.add_argument(
        "--readonly",
        action="store_true",
        help="Mark copied files read-only after creation.",
    )
    p.add_argument(
        "--keep-tests",
        action="store_true",
        help="Do not strip tests/ and test/ directories.",
    )
    p.add_argument(
        "--exclude",
        action="append",
        default=[],
        help="Extra directory name to exclude (repeatable).",
    )
    p.add_argument(
        "--include-dir",
        action="append",
        default=[],
        help="Directory name to remove from default exclusion list (repeatable).",
    )
    p.add_argument(
        "--force",
        action="store_true",
        help="Overwrite existing non-empty --dest in prepare mode.",
    )
    return p


def main(argv: Iterable[str] | None = None) -> int:
    args = _build_parser().parse_args(list(argv) if argv is not None else None)
    try:
        if args.verify:
            if not args.manifest:
                print("ERROR: --manifest is required in --verify mode", file=sys.stderr)
                return 2
            res = verify_sandbox(args.dest, args.manifest)
            print(json.dumps(res, ensure_ascii=False, indent=2))
            return 0 if res["ok"] else 1

        if not args.source:
            print("ERROR: --source is required in prepare mode", file=sys.stderr)
            return 2

        excluded = set(DEFAULT_EXCLUDED_DIRS)
        if args.keep_tests:
            excluded.discard("tests")
            excluded.discard("test")
        for inc in args.include_dir:
            excluded.discard(inc)
        for exc in args.exclude:
            excluded.add(exc)

        rec = prepare_sandbox(
            source=args.source,
            dest=args.dest,
            excluded_dirs=excluded,
            excluded_suffixes=set(DEFAULT_EXCLUDED_SUFFIXES),
            readonly=args.readonly,
            force=args.force,
            manifest_path=args.manifest,
        )
        summary = {k: v for k, v in rec.items() if k != "files"}
        print(json.dumps(summary, ensure_ascii=False, indent=2))
        return 0
    except (FileNotFoundError, FileExistsError, ValueError, json.JSONDecodeError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
