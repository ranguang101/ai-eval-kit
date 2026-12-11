import ast
import json
import subprocess
import sys
from pathlib import Path

import pytest

from evalkit.adapters import stability_replay
from evalkit.contracts import decode_json, sha256, validate
from evalkit.runner import source_state

ROOT = Path(__file__).resolve().parents[1]
SPEC = ROOT / "specs" / "stability_mvp_4cases.json"


def cli(command, *args, expected=0, diagnostic=None):
    result = subprocess.run(
        [sys.executable, "-X", "utf8", "-m", "evalkit", command, *map(str, args)],
        cwd=ROOT, capture_output=True, timeout=120,
    )
    assert result.returncode == expected, result.stderr.decode("utf-8", errors="replace")
    if diagnostic is not None:
        assert diagnostic in result.stderr.decode("utf-8", errors="replace")
    assert len(result.stdout.splitlines()) == 1
    return decode_json(result.stdout)


def run_case(out, case="case-1", spec=SPEC, **kwargs):
    return cli("run", "--spec", spec, "--case", case, "--run-dir", out, **kwargs)


def evaluate_case(directory, spec=SPEC, **kwargs):
    return cli("evaluate", "--spec", spec, "--run", directory / "run.json", **kwargs)


def test_four_samples_native_cli(tmp_path):
    target = stability_replay.root_path()
    old_workbench = Path("D:/agent-test-workbench")
    before_target = source_state(target)
    before_workbench = source_state(old_workbench)
    expected_outcomes = {
        "case-1": ("PASS", 0), "case-2": ("PASS", 0),
        "case-3": ("FAIL", 1), "case-4": ("INCONCLUSIVE", 0),
    }
    try:
        for case_id, (status, exit_code) in expected_outcomes.items():
            directory = tmp_path / case_id
            directory.mkdir()
            summary = cli(
                "run", "--spec", SPEC, "--case", case_id, "--run-dir", directory,
                "--host", "施工宿主", "--host-version", "1", "--model", "test-model", "--session-id", "s1",
                "--identity-source", "self_reported", "--isolation-mode", "subprocess",
                "--session-reset", "false", "--environment-reset", "false", "--cache-used", "false",
            )
            assert summary["target_exit_code"] == 0
            assert evaluate_case(directory, expected=exit_code)["overall_status"] == status
            run = decode_json((directory / "run.json").read_bytes())
            evaluation = decode_json((directory / "eval.json").read_bytes())
            validate("run_record", run)
            validate("eval_result", evaluation)
            assert run["case_id"] == evaluation["case_id"] == case_id
            assert run["run_id"] == evaluation["run_id"]
            assert run["spec_sha256"] == sha256(SPEC.read_bytes())
            assert evaluation["run_sha256"] == sha256((directory / "run.json").read_bytes())
            assert run["actors"] == evaluation["actors"]
            roles = {actor["role"]: actor for actor in run["actors"]}
            assert roles["driver"]["host"] == "施工宿主"
            assert roles["driver"]["environment_reset"] is False
            assert roles["target_model"]["model_identity"] == "N/A"
            assert roles["judge"]["identity_source"] == "missing"
            assert run["execution"]["argv"][1:4] == ["-X", "utf8", "-B"]
            checks = {check["check_id"]: check for check in evaluation["checks"]}
            observed = decode_json((directory / "observation.json").read_bytes())
            native = decode_json((directory / "control" / "native.json").read_bytes())
            if case_id == "case-1":
                assert checks["positive-reference"]["observed"]["line"] == 35
                assert "TransitionEffect(" in checks["positive-reference"]["observed"]["source_line"]
            if case_id == "case-2":
                assert checks["positive-reference"]["status"] == "N/A"
                assert checks["positive-reference"]["applicability"] == "not_applicable"
                assert observed["candidates"] == []
            if case_id == "case-3":
                assert run["detector"]["side"] == "old_execution"
                assert run["detector"]["detector_name"] == native["old_detector"]["detector_name"]
                assert observed["candidates"] == []
                assert checks["target-candidate"]["status"] == "FAIL"
            if case_id == "case-4":
                assert "candidates" not in observed
                assert observed["hit"] and observed["finding_count"] == 1
                assert {artifact["type"] for artifact in run["artifacts"]} == {"source", "observation"}
                assert next(a for a in run["artifacts"] if a["type"] == "observation")["coverage"] == "partial"
                assert any(sample["new_execution"]["findings"] for sample in native["diff_samples"])
                missing = " ".join(checks["target-candidate"]["missing_evidence"])
                assert all(field in missing for field in ("rule ID", "file path", "line number", "code reference"))
            if status in ("FAIL", "INCONCLUSIVE"):
                divergence = evaluation["first_observable_divergence"]
                assert divergence["status"] == status
                assert divergence["observed_location"]["evidence_refs"]
                assert divergence["root_cause_hypothesis"] is None
    finally:
        assert source_state(target) == before_target
        assert source_state(old_workbench) == before_workbench


@pytest.mark.parametrize("empty", [True, False])
def test_no_applicable_required_checks(tmp_path, empty):
    spec = decode_json(SPEC.read_bytes())
    case = spec["cases"]["case-1"]
    case["checks"] = [] if empty else [
        {**check, "applicability": {"fact": "candidate_expected", "equals": False}}
        for check in case["checks"]
    ]
    path = tmp_path / "spec.json"
    path.write_text(json.dumps(spec), encoding="utf-8")
    directory = tmp_path / "run"
    run_case(directory, spec=path)
    assert evaluate_case(directory, spec=path)["overall_status"] == "NO_APPLICABLE_CHECKS"
    result = decode_json((directory / "eval.json").read_bytes())
    assert all(check["status"] == "N/A" for check in result["checks"])


def test_schema_nonempty_and_no_overwrite(tmp_path):
    bad_spec = tmp_path / "bad.json"
    bad_spec.write_text('{"schema_version":"unsupported"}', encoding="utf-8")
    directory = tmp_path / "run"
    run_case(directory, spec=bad_spec, expected=2)
    assert not directory.exists()
    run_case(directory)
    saved = (directory / "run.json").read_bytes()
    run_case(directory, expected=2)
    assert (directory / "run.json").read_bytes() == saved
    evaluate_case(directory)
    saved_eval = (directory / "eval.json").read_bytes()
    evaluate_case(directory, expected=2)
    assert (directory / "eval.json").read_bytes() == saved_eval


@pytest.mark.parametrize(
    "tamper", ["artifact_bytes", "artifact_run", "observation_identity", "case_identity", "spec_bytes", "run_schema"],
)
def test_integrity_rejection(tmp_path, tamper):
    spec = tmp_path / "spec.json"
    spec.write_bytes(SPEC.read_bytes())
    directory = tmp_path / "run"
    run_case(directory, spec=spec)
    run_path = directory / "run.json"
    run = decode_json(run_path.read_bytes())
    artifact = next(a for a in run["artifacts"] if a["type"] == "observation")
    observed = directory / artifact["path"]
    if tamper == "artifact_bytes":
        observed.write_bytes(observed.read_bytes() + b" ")
    elif tamper == "artifact_run":
        artifact["run_id"] = "another-run"
    elif tamper == "observation_identity":
        observation = decode_json(observed.read_bytes())
        observation["run_id"] = "another-run"
        observed.write_text(json.dumps(observation), encoding="utf-8")
        artifact["sha256"] = sha256(observed.read_bytes())
    elif tamper == "case_identity":
        run["case_id"] = "case-3"
    elif tamper == "spec_bytes":
        spec.write_bytes(spec.read_bytes() + b" ")
    else:
        del run["actors"]
    run_path.write_text(json.dumps(run), encoding="utf-8")
    evaluate_case(directory, spec=spec, expected=2)
    assert not (directory / "eval.json").exists()


def test_nonzero_target_exit_is_recorded(tmp_path, monkeypatch, capsysbinary):
    from evalkit.cli import main

    override = tmp_path / "exit.py"
    override.write_text("raise SystemExit(7)\n", encoding="utf-8")
    monkeypatch.setattr(
        stability_replay, "command",
        lambda root, out: [sys.executable, "-X", "utf8", "-B", str(override)],
    )
    directory = tmp_path / "run"
    assert main(["run", "--spec", str(SPEC), "--case", "case-1", "--run-dir", str(directory)]) == 0
    assert decode_json(capsysbinary.readouterr().out)["target_exit_code"] == 7
    assert evaluate_case(directory)["overall_status"] == "INCONCLUSIVE"


@pytest.mark.parametrize("recompute_record_digest", [False, True])
@pytest.mark.parametrize(("field", "replacement"), [
    (("actors", 0, "model_identity"), "rewritten-model"),
    (("actors", 0, "cache_used"), True),
    (("actors", 2, "session_id"), "rewritten-session"),
    (("detector", "detector_name"), "rewritten-detector"),
    (("execution", "duration_ms"), 999999),
    (("execution_status",), "nonzero_exit"),
    (("artifacts", 1, "source"), "rewritten-collection-source"),
])
def test_run_metadata_tampering(tmp_path, field, replacement, recompute_record_digest):
    directory = tmp_path / "run"
    run_case(directory)
    run_path = directory / "run.json"
    run = decode_json(run_path.read_bytes())
    modified = run
    for key in field[:-1]:
        modified = modified[key]
    modified[field[-1]] = replacement
    if recompute_record_digest:
        del run["record_sha256"]
        canonical = json.dumps(run, ensure_ascii=False, separators=(",", ":"), sort_keys=True)
        run["record_sha256"] = sha256(canonical.encode("utf-8"))
    run_path.write_text(json.dumps(run), encoding="utf-8")
    diagnostic = "Observation binding digest" if recompute_record_digest else "Run record digest mismatch"
    evaluate_case(directory, expected=2, diagnostic=diagnostic)
    assert not (directory / "eval.json").exists()


def test_run_digest_ignores_json_formatting(tmp_path):
    directory = tmp_path / "run"
    cli("run", "--spec", SPEC, "--case", "case-1", "--run-dir", directory, "--host", "施工宿主")
    run_path = directory / "run.json"
    run = decode_json(run_path.read_bytes())
    run_path.write_text(json.dumps(run, sort_keys=True, indent=2), encoding="utf-8")
    assert evaluate_case(directory)["overall_status"] == "PASS"
    assert decode_json((directory / "eval.json").read_bytes())["run_sha256"] == sha256(run_path.read_bytes())


def test_no_old_repository_imports():
    old_roots = (stability_replay.root_path(), Path("D:/agent-test-workbench"))
    old_modules = {
        path.stem for root in old_roots for path in root.glob("*.py")
    } | {
        path.name for root in old_roots for path in root.iterdir() if (path / "__init__.py").is_file()
    }
    local_files = subprocess.check_output(
        ["git", "ls-files", "--cached", "--others", "--exclude-standard", "-z"], cwd=ROOT,
    ).decode("utf-8").split("\0")
    for relative in local_files:
        if not relative.endswith(".py"):
            continue
        tree = ast.parse((ROOT / relative).read_text(encoding="utf-8"), filename=relative)
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                names = [alias.name.split(".")[0] for alias in node.names]
            elif isinstance(node, ast.ImportFrom) and node.level == 0:
                names = [node.module.split(".")[0]]
            else:
                continue
            assert not (set(names) & old_modules), (relative, node.lineno, names)
