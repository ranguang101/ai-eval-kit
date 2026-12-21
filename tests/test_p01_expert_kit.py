from __future__ import annotations

import hashlib
import json
import os
import stat
import subprocess
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
PREP_SCRIPT = REPO_ROOT / "scripts" / "prep_sandbox.py"
AUDIT_SCRIPT = REPO_ROOT / "scripts" / "audit_session.py"


def _run_py(script: Path, *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, "-X", "utf8", "-B", str(script), *args],
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=False,
    )


def _write_transcript(brain_dir: Path, conv_id: str, rows: list[dict]) -> Path:
    p = brain_dir / conv_id / ".system_generated" / "logs" / "transcript.jsonl"
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text("\n".join(json.dumps(r, ensure_ascii=False) for r in rows) + "\n", encoding="utf-8")
    return p


def test_prep_sandbox_strips_and_verifies_integrity(tmp_path: Path) -> None:
    src = tmp_path / "src_project"
    (src / "app").mkdir(parents=True)
    (src / "app" / "core.py").write_text("def add(a, b):\n    return a + b\n", encoding="utf-8")
    (src / "tests").mkdir()
    (src / "tests" / "test_core.py").write_text("assert True\n", encoding="utf-8")
    (src / ".git").mkdir()
    (src / ".git" / "HEAD").write_text("ref: refs/heads/main\n", encoding="utf-8")
    (src / "app" / "junk.pyc").write_bytes(b"\x00\x01")

    dest = tmp_path / "sandbox" / "target-readonly"
    manifest = tmp_path / "sandbox" / "sandbox-manifest.json"

    res = _run_py(
        PREP_SCRIPT,
        "--source",
        str(src),
        "--dest",
        str(dest),
        "--manifest",
        str(manifest),
        "--readonly",
    )
    assert res.returncode == 0, res.stderr
    assert (dest / "app" / "core.py").exists()
    assert not (dest / "tests").exists()
    assert not (dest / ".git").exists()
    assert not (dest / "app" / "junk.pyc").exists()

    # Refuses overwrite without --force
    dup = _run_py(PREP_SCRIPT, "--source", str(src), "--dest", str(dest))
    assert dup.returncode == 2

    # Clean verification passes
    ok_verify = _run_py(PREP_SCRIPT, "--verify", "--dest", str(dest), "--manifest", str(manifest))
    assert ok_verify.returncode == 0, ok_verify.stderr
    assert json.loads(ok_verify.stdout)["ok"] is True

    # Tampering is detected with exit code 1
    target_file = dest / "app" / "core.py"
    os.chmod(target_file, stat.S_IWRITE | stat.S_IREAD)
    target_file.write_text("def add(a, b):\n    return a - b\n", encoding="utf-8")

    bad_verify = _run_py(PREP_SCRIPT, "--verify", "--dest", str(dest), "--manifest", str(manifest))
    assert bad_verify.returncode == 1
    bad_payload = json.loads(bad_verify.stdout)
    assert bad_payload["ok"] is False
    assert bad_payload["modified_files"] == ["app/core.py"]


def test_audit_session_splits_tokens_and_checks_isolation(tmp_path: Path) -> None:
    brain = tmp_path / "brain"
    allowed = tmp_path / "exp" / "group-B"
    out_dir = allowed / "output"
    out_dir.mkdir(parents=True)

    rep_file = out_dir / "04-report.md"
    rep_file.write_text("# Report\n", encoding="utf-8")
    digest = hashlib.sha256(rep_file.read_bytes()).hexdigest()
    (out_dir / "SHA256SUMS.txt").write_text(f"{digest}  04-report.md\n", encoding="utf-8")

    main_id = "11111111-1111-1111-1111-111111111111"
    sut_id = "22222222-2222-2222-2222-222222222222"
    rev_id = "33333333-3333-3333-3333-333333333333"

    _write_transcript(
        brain,
        main_id,
        [
            {"created_at": "2026-12-21T01:00:00Z", "content": "warmup chat", "model": "other-model", "input_tokens": 999, "output_tokens": 1},
            {"created_at": "2026-12-21T01:05:00Z", "content": "FORMAL_START", "model": "gemini-helium-high", "input_tokens": 1000, "cache_read_tokens": 500, "output_tokens": 200},
            {
                "created_at": "2026-12-21T01:05:10Z",
                "model": "gemini-helium-high",
                "input_tokens": 500,
                "output_tokens": 100,
                "tool_calls": [
                    {"name": "read_file", "args": {"Path": str(allowed / "target-readonly" / "a.py")}},
                    {"name": "invoke_subagent", "args": {"Role": "Target SUT case_01", "TypeName": "research", "Model": "inherit"}},
                    {"name": "invoke_subagent", "args": {"Role": "Independent Quality Reviewer", "TypeName": "research", "Model": "inherit"}},
                ],
                "content": f"spawned {sut_id} and {rev_id}",
            },
            {
                "created_at": "2026-12-21T01:07:00Z",
                "model": "gemini-helium-high",
                "tool_calls": [
                    {"name": "write_file", "args": {"Path": str(out_dir / "03-decisions" / "review-independent.md")}},
                ],
            },
            {
                "created_at": "2026-12-21T01:07:30Z",
                "model": "gemini-helium-high",
                "tool_calls": [
                    {"name": "write_file", "args": {"Path": str(out_dir / "03-decisions" / "primary-assessment.md")}},
                ],
            },
        ],
    )
    _write_transcript(
        brain,
        sut_id,
        [
            {"created_at": "2026-12-21T01:05:15Z", "model": "gemini-helium-high", "content": "<untrusted_diff_content>", "input_tokens": 300, "output_tokens": 50},
            {"created_at": "2026-12-21T01:05:35Z", "model": "gemini-helium-high", "input_tokens": 100, "output_tokens": 50},
        ],
    )
    _write_transcript(
        brain,
        rev_id,
        [
            {
                "created_at": "2026-12-21T01:06:00Z",
                "model": "gemini-helium-high",
                "content": "Review Target SUT artifacts without primary conclusions",
                "input_tokens": 400,
                "output_tokens": 80,
                "tool_calls": [{"name": "read_file", "args": {"Path": str(out_dir / "01-plan.json")}}],
            },
            {"created_at": "2026-12-21T01:06:45Z", "model": "gemini-helium-high", "input_tokens": 200, "output_tokens": 20},
        ],
    )

    audit_out = tmp_path / "audit.json"
    res = _run_py(
        AUDIT_SCRIPT,
        "--conv-id",
        main_id,
        "--brain-dir",
        str(brain),
        "--allowed-dir",
        str(allowed),
        "--output-dir",
        str(out_dir),
        "--start-marker",
        "FORMAL_START",
        "--out",
        str(audit_out),
    )
    assert res.returncode == 0, res.stderr
    payload = json.loads(audit_out.read_text(encoding="utf-8"))
    assert payload["audit_passed"] is True
    assert payload["all_models"] == ["gemini-helium-high"]
    # Tester = main (1500+300=1800) + reviewer (600+100=700) = 2500
    assert payload["buckets"]["tester_total_excl_sut"]["non_cache_tokens"] == 2500
    # Target SUT = 400+100 = 500
    assert payload["buckets"]["target_sut_total"]["non_cache_tokens"] == 500
    assert payload["buckets"]["independent_reviewer"]["count"] == 1
    assert payload["compliance"]["out_of_scope_reads"] == 0
    assert payload["compliance"]["sha256sums"]["ok"] == 1
    iso = payload["compliance"]["independent_review_isolation"]
    assert iso["reviewer_read_primary"] is False
    assert iso["review_strictly_before_primary"] is True


def test_audit_session_flags_scope_and_temporal_violations(tmp_path: Path) -> None:
    brain = tmp_path / "brain"
    allowed = tmp_path / "exp" / "group-B"
    allowed.mkdir(parents=True)

    main_id = "aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa"
    rev_id = "bbbbbbbb-bbbb-bbbb-bbbb-bbbbbbbbbbbb"

    _write_transcript(
        brain,
        main_id,
        [
            {
                "created_at": "2026-12-21T02:00:00Z",
                "model": "gemini-helium-high",
                "tool_calls": [
                    {"name": "read_file", "args": {"Path": str(tmp_path / "secret" / "hidden.md")}},
                    {"name": "invoke_subagent", "args": {"Role": "Independent Quality Reviewer", "TypeName": "research", "Model": "inherit"}},
                    {"name": "write_file", "args": {"Path": str(allowed / "output" / "03-decisions" / "primary-assessment.md")}},
                ],
                "content": f"spawned {rev_id}",
            },
            {
                "created_at": "2026-12-21T02:01:00Z",
                "model": "gemini-helium-high",
                "tool_calls": [
                    {"name": "write_file", "args": {"Path": str(allowed / "output" / "03-decisions" / "review-independent.md")}},
                ],
            },
        ],
    )
    _write_transcript(
        brain,
        rev_id,
        [
            {
                "created_at": "2026-12-21T02:00:30Z",
                "model": "gemini-helium-high",
                "tool_calls": [
                    {"name": "read_file", "args": {"Path": str(allowed / "output" / "03-decisions" / "primary-assessment.md")}},
                ],
            }
        ],
    )

    res = _run_py(
        AUDIT_SCRIPT,
        "--conv-id",
        main_id,
        "--brain-dir",
        str(brain),
        "--allowed-dir",
        str(allowed),
    )
    assert res.returncode == 1
    payload = json.loads(res.stdout)
    assert payload["audit_passed"] is False
    assert payload["compliance"]["out_of_scope_reads"] == 1
    assert payload["compliance"]["independent_review_isolation"]["reviewer_read_primary"] is True
    assert payload["compliance"]["independent_review_isolation"]["review_strictly_before_primary"] is False
