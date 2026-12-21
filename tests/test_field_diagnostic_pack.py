from __future__ import annotations

import hashlib
import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]

PORTABLE_ITEMS = [
    "hosts/README.md",
    "hosts/antigravity/SKILL.md",
    "hosts/codex/SKILL.md",
    "templates/dispatch-prompt-single.md",
    "templates/diagnostic-report.md",
    "examples/testcase-delta",
]

MD_LINK_RE = re.compile(r"\[[^\]]+\]\(([^)]+)\)")


def _run_py(script: Path, *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, "-X", "utf8", "-B", str(script), *args],
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=False,
    )


def _check_relative_markdown_links(root: Path) -> list[str]:
    broken: list[str] = []
    for md in sorted(root.rglob("*.md")):
        # diagnostic-report.md is a template containing placeholder artifacts/* links
        is_report_template = md.relative_to(root).as_posix() == "templates/diagnostic-report.md"
        text = md.read_text(encoding="utf-8")
        for match in MD_LINK_RE.finditer(text):
            raw_target = match.group(1).strip()
            if raw_target.startswith(("http://", "https://", "mailto:", "#")):
                continue
            target_path = raw_target.split("#", 1)[0]
            if not target_path:
                continue
            if is_report_template and target_path.startswith("artifacts/"):
                continue
            resolved = (md.parent / target_path).resolve()
            if not resolved.exists():
                broken.append(f"{md.relative_to(root).as_posix()} -> {raw_target}")
    return broken


def test_portable_daily_pack_links_and_standalone_example(tmp_path: Path) -> None:
    pack = tmp_path / "daily-pack"
    for rel in PORTABLE_ITEMS:
        src = REPO_ROOT / rel
        dst = pack / rel
        if src.is_dir():
            shutil.copytree(src, dst)
        else:
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src, dst)

    # Confirm excluded repo-only directories are absent
    for excluded in ("experiments", "scripts", "evalkit", "schemas", "specs"):
        assert not (pack / excluded).exists()

    # Zero broken relative markdown links inside the standalone daily pack
    assert _check_relative_markdown_links(pack) == []

    # Standalone example executes cleanly without repo dependencies
    example = pack / "examples" / "testcase-delta"
    prompt_builder = example / "project" / "prompt_builder.py"
    exporter = example / "project" / "exporter.py"
    existing = example / "samples" / "existing_suite.json"
    req_v2 = example / "samples" / "requirement_v2.md"
    raw_v2 = example / "sample-run" / "artifacts" / "sut-raw-v2.json"

    before_hash = hashlib.sha256(existing.read_bytes()).hexdigest()

    out_dir = tmp_path / "isolated-out"
    res_prompt = _run_py(
        prompt_builder,
        "--requirement",
        str(req_v2),
        "--existing",
        str(existing),
        "--out",
        str(out_dir / "prompt-v2.txt"),
    )
    assert res_prompt.returncode == 0, res_prompt.stderr
    assert "每天最多提交 **10 次**" in (out_dir / "prompt-v2.txt").read_text(encoding="utf-8")

    default_out = out_dir / "exported-default.json"
    res_default = _run_py(
        exporter,
        "--existing",
        str(existing),
        "--generated",
        str(raw_v2),
        "--out",
        str(default_out),
    )
    assert res_default.returncode == 0, res_default.stderr
    default_cases = {c["id"]: c for c in json.loads(default_out.read_text(encoding="utf-8"))["cases"]}
    assert default_cases["TC-06"]["expected"] == "reject"
    assert "TC-10" in default_cases and "TC-11" in default_cases

    overwrite_out = out_dir / "exported-overwrite.json"
    res_overwrite = _run_py(
        exporter,
        "--existing",
        str(existing),
        "--generated",
        str(raw_v2),
        "--overwrite-existing",
        "--out",
        str(overwrite_out),
    )
    assert res_overwrite.returncode == 0, res_overwrite.stderr
    overwrite_cases = {c["id"]: c for c in json.loads(overwrite_out.read_text(encoding="utf-8"))["cases"]}
    assert overwrite_cases["TC-06"]["expected"] == "allow"
    assert overwrite_cases["TC-AMT-01"]["expected"] == "allow"
    assert overwrite_cases["TC-AMT-02"]["expected"] == "reject"

    # Original sample file untouched
    assert hashlib.sha256(existing.read_bytes()).hexdigest() == before_hash


def test_experiment_and_daily_order_are_strictly_separated() -> None:
    ab_prompt = (REPO_ROOT / "templates" / "dispatch-prompt-ab.md").read_text(encoding="utf-8")
    assert "experiments/hosts/" in ab_prompt
    assert "复核先落盘" in ab_prompt

    for host in ("antigravity", "codex"):
        exp_skill = (REPO_ROOT / "experiments" / "hosts" / host / "SKILL.md").read_text(encoding="utf-8")
        assert "03-decisions/review-independent.md" in exp_skill
        assert "待复核落盘后" in exp_skill

        daily_skill = (REPO_ROOT / "hosts" / host / "SKILL.md").read_text(encoding="utf-8")
        assert "主测先留初判" in daily_skill
        assert "primary-note.md" in daily_skill
        assert "review-note.md" in daily_skill

    # Also verify no broken links across repo docs added/updated
    docs_to_check = [
        REPO_ROOT / "README.md",
        REPO_ROOT / "hosts" / "README.md",
        REPO_ROOT / "experiments" / "README.md",
        REPO_ROOT / "experiments" / "hosts" / "antigravity" / "SKILL.md",
        REPO_ROOT / "experiments" / "hosts" / "codex" / "SKILL.md",
        REPO_ROOT / "templates" / "dispatch-prompt-ab.md",
    ]
    broken: list[str] = []
    for md in docs_to_check:
        for match in MD_LINK_RE.finditer(md.read_text(encoding="utf-8")):
            raw_target = match.group(1).strip()
            if raw_target.startswith(("http://", "https://", "mailto:", "#")):
                continue
            target_path = raw_target.split("#", 1)[0]
            if not target_path:
                continue
            if not (md.parent / target_path).resolve().exists():
                broken.append(f"{md.relative_to(REPO_ROOT).as_posix()} -> {raw_target}")
    assert broken == []
