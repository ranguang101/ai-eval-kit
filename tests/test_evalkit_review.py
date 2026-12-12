import shutil
from uuid import uuid4

import pytest

from evalkit.contracts import decode_json, json_bytes, observation_binding_digest, run_record_digest, sha256
from evalkit.draft import DRAFT_KEYS
from evalkit.review_data import evidence_snapshot_digest
from test_evalkit_core import SPEC, cli, evaluate_case, run_case

INJECTION = '</script><img src="https://example.invalid/escape" onerror="globalThis.injected=1"><script>globalThis.injected=1</script>'


def read(path):
    return decode_json(path.read_bytes())


def write(path, data):
    path.write_bytes(json_bytes(data) + b"\n")
    return path


@pytest.fixture(scope="module")
def native_cases(tmp_path_factory):
    root = tmp_path_factory.mktemp("native-review")
    for number in range(1, 5):
        case = f"case-{number}"
        directory = root / case
        cli(
            "run", "--spec", SPEC, "--case", case, "--run-dir", directory, "--host", "host-a",
            "--identity-source", "host_observed", "--session-id", f"session-{number}",
            "--isolation-mode", "isolated-process", "--session-reset", "true",
            "--environment-reset", "true", "--cache-used", "false",
        )
        evaluate_case(directory, expected=1 if number == 3 else 0)
    return root


def report(path, *records, extra=()):
    return cli("report", "--records", *records, "--output", path, "--seed", 42, *extra)


def clone_run(original, dest, host, *, candidates=None, cache=False, mode="fresh", reset=True):
    shutil.copytree(original, dest, ignore=shutil.ignore_patterns("eval.json"))
    run_path = dest / "run.json"
    run = read(run_path)
    run["run_id"] = uuid4().hex
    driver = next(actor for actor in run["actors"] if actor["role"] == "driver")
    driver.update(host=host, session_id=run["run_id"], cache_used=cache, execution_mode=mode, session_reset=reset)
    for artifact in run["artifacts"]:
        artifact["run_id"] = run["run_id"]
    observed_path = dest / "observation.json"
    observed = read(observed_path)
    observed["run_id"] = run["run_id"]
    if candidates is not None:
        observed["candidates"] = candidates
    observed["run_binding_sha256"] = observation_binding_digest(run)
    write(observed_path, observed)
    next(a for a in run["artifacts"] if a["type"] == "observation")["sha256"] = sha256(observed_path.read_bytes())
    run["record_sha256"] = run_record_digest(run)
    write(run_path, run)
    evaluate_case(dest, expected=1 if candidates == [] else 0)
    return dest / "eval.json"


def test_report_suite(native_cases, tmp_path):
    pages = tmp_path / "edge-pages"
    pages.mkdir()
    refs = {f"case-{i}": native_cases / f"case-{i}" / "eval.json" for i in range(1, 5)}
    for name, case in [("pass", "case-1"), ("fail", "case-3"), ("inconclusive", "case-4")]:
        report(pages / f"{name}.html", refs[case])
    bad = clone_run(native_cases / "case-1", tmp_path / "other", "host-b", candidates=[])
    repeated = clone_run(native_cases / "case-1", tmp_path / "repeat", "host-c", candidates=[], cache=True)
    replayed = clone_run(native_cases / "case-1", tmp_path / "replayed", "host-d", mode="replay")
    unverified = clone_run(native_cases / "case-1", tmp_path / "unverified", "host-e", reset=False)
    assert report(pages / "conflict.html", refs["case-1"], bad, repeated, replayed, unverified) == {
        "records": 5, "independent_runs": 2, "excluded_runs": 3,
    }
    conflict = (pages / "conflict.html").read_text(encoding="utf-8")
    assert conflict.index('data-kind="conflict"') < conflict.index('data-kind="signature"') < conflict.index('data-kind="audit"')
    assert conflict.count('data-kind="audit"') == 1
    assert "target-candidate:FAIL · 2 次" in conflict
    assert "命中缓存" in conflict and "隔离未证实" in conflict and "草稿复跑" in conflict

    variants = []
    for name, no_checks in [("no-applicable", True), ("all-na", False)]:
        spec = read(SPEC)
        checks = spec["cases"]["case-1"]["checks"]
        if no_checks:
            checks.clear()
        else:
            for check in checks:
                check["applicability"] = {"fact": "candidate_expected", "equals": False}
        spec_path = write(tmp_path / f"{name}.json", spec)
        directory = tmp_path / name
        run_case(directory, spec=spec_path)
        evaluate_case(directory, spec=spec_path)
        evaluation = directory / "eval.json"
        variants.append(evaluation)
        path = pages / f"{name}.html"
        report(path, evaluation)
        page = path.read_text(encoding="utf-8")
        assert 'class="pill neutral">NO_APPLICABLE_CHECKS' in page and 'class="pill pass"' not in page
    invalid_page = tmp_path / "invalid.html"
    report(invalid_page, refs["case-1"], *variants)
    text = invalid_page.read_text(encoding="utf-8")
    assert 'data-kind="invalid"' in text and 'data-kind="conflict"' not in text

    attacked = clone_run(native_cases / "case-1", tmp_path / "host-injection", INJECTION)
    data = read(attacked)
    data["checks"][0]["expected"] = INJECTION
    write(attacked, data)
    report(pages / "injection.html", attacked)
    document = (pages / "injection.html").read_text(encoding="utf-8")
    assert INJECTION not in document and "&lt;img" in document and "\\u003cimg" in document

    missing = write(tmp_path / "missing.eval.json", read(refs["case-1"]))
    report(tmp_path / "missing.html", missing)
    absent = (tmp_path / "missing.html").read_text(encoding="utf-8")
    assert "证据不可得" in absent and 'class="pill pass"' not in absent
    write(pages / "manifest.json", {"spec": SPEC.as_posix()})


def assemble_draft(path, payload):
    raw = json_bytes(payload)
    return write(path, {"schema_version": "2.0", "payload_json": raw.decode(), "draft_sha256": sha256(raw)})


def test_draft_replay_and_rejections(native_cases, tmp_path):
    origin = native_cases / "case-2"
    eval_file = origin / "eval.json"
    original = eval_file.read_bytes()
    evaluation = decode_json(original)
    # Keep the original run intact while exercising a legitimate null expectation.
    location = tmp_path / "origin"
    shutil.copytree(origin, location)
    eval_file = location / "eval.json"
    check = evaluation["checks"][0]
    check["expected"] = None
    write(eval_file, evaluation)
    payload = {
        **{key: evaluation[key] for key in DRAFT_KEYS},
        "eval_path": eval_file.as_posix(), "eval_sha256": sha256(eval_file.read_bytes()),
        "spec_path": SPEC.as_posix(),
        "evidence_snapshot_sha256": evidence_snapshot_digest(read(location / "run.json")),
        "reviewer": "审阅员", "reviewed_at": "2026-12-12T00:00:00Z",
        "reviews": [{"check_id": check["check_id"], "automatic_status": check["status"], "expected": None,
                     "verdict": "confirm", "reason": "核对过原件"}],
    }
    draft = assemble_draft(tmp_path / "draft.json", payload)
    new = tmp_path / "rerun"
    summary = cli("replay", "--draft", draft, "--run-dir", new, "--host", "review-driver")
    assert summary["spec_changed"] is False and summary["parent_run_id"] == evaluation["run_id"]
    run = read(new / "run.json")
    assert run["actors"][0]["execution_mode"] == "replay"
    assert run["parent_run_id"] == evaluation["run_id"] == read(new / "eval.json")["parent_run_id"]
    assert (origin / "eval.json").read_bytes() == original
    for suffix, update in [
        ("shell", {"replay_command": "echo unexpected"}),
        ("input", {"input_sha256": "0" * 64}),
        ("snapshot", {"evidence_snapshot_sha256": "0" * 64}),
        ("blank", {"reviews": [{**payload["reviews"][0], "reason": " "}]}),
    ]:
        invalid = assemble_draft(tmp_path / f"{suffix}.json", {**payload, **update})
        dest = tmp_path / suffix
        cli("replay", "--draft", invalid, "--run-dir", dest, expected=2)
        assert not dest.exists()
    altered = read(draft)
    altered["payload_json"] += " "
    cli("replay", "--draft", write(tmp_path / "tampered.json", altered), "--run-dir", tmp_path / "tampered", expected=2)

    changed = read(SPEC)
    changed["cases"]["case-2"]["checks"] = []
    changed_spec = write(tmp_path / "changed.json", changed)
    result = cli("replay", "--draft", draft, "--spec", changed_spec, "--run-dir", tmp_path / "changed")
    assert result["spec_changed"] is True and result["overall_status"] == "NO_APPLICABLE_CHECKS"
    assert (origin / "eval.json").read_bytes() == original


def test_judge_blind_request_and_merge(native_cases, tmp_path):
    directory = tmp_path / "judge-run"
    spec = read(SPEC)
    spec["cases"]["case-3"]["semantic_checks"] = [
        {"check_id": "target-candidate", "clause": "Does the reported candidate support manual review?",
         "evidence": ["observation"]},
        {"check_id": "source-question", "clause": "Does the source contain the subject being reviewed?",
         "evidence": ["source"]},
    ]
    spec_path = write(tmp_path / "semantic.json", spec)
    eval_path = directory / "eval.json"
    run_case(directory, case="case-3", spec=spec_path)
    evaluate_case(directory, spec=spec_path, expected=1)
    request_path = directory / "judge_request.json"
    cli("judge-prepare", "--spec", spec_path, "--eval", eval_path, "--out", request_path)
    request = read(request_path)
    assert "overall_status" not in request and "checks" not in request
    assert all(set(item) == {"check_id", "clause", "evidence"} for item in request["items"])
    cli("judge-prepare", "--spec", SPEC, "--eval", native_cases / "case-1" / "eval.json",
        "--out", tmp_path / "unused.json", expected=2)
    receipt = {
        **{key: request[key] for key in ("schema_version", "case_id", "run_id", "spec_sha256",
                                         "request_sha256", "evidence_bundle_sha256")},
        "judge": {"role": "judge", "host": "external", "host_version": "1", "model_identity": "review-model",
                  "session_id": "judge-one", "identity_source": "self_reported", "isolation_mode": "offline-review",
                  "session_reset": True, "environment_reset": None, "cache_used": False, "execution_mode": "fresh"},
        "decisions": [{"check_id": item["check_id"], "status": "PASS", "reason": "Independent semantic answer"}
                      for item in request["items"]],
    }
    receipt_path = tmp_path / "judge-receipt.json"
    result_path = directory / "judge_result.json"

    def finalize(receipt_file, expected, destination=result_path, request_file=request_path):
        return cli("judge-finalize", "--request", request_file, "--receipt", receipt_file,
                   "--eval", eval_path, "--out", destination, expected=expected)

    finalize(receipt_path, 2)
    for change in [
        {"request_sha256": "0" * 64}, {"run_id": "other"},
        {"decisions": receipt["decisions"][:1]}, {"decisions": receipt["decisions"][:1] * 2},
        {"judge": {**receipt["judge"], "session_id": ""}},
    ]:
        finalize(write(receipt_path, {**receipt, **change}), 2)
        assert not result_path.exists()
    changed_request = {**request, "items": [{**request["items"][0], "clause": "changed"}, *request["items"][1:]]}
    finalize(write(receipt_path, receipt), 2, request_file=write(tmp_path / "rewritten-request.json", changed_request))
    assert finalize(write(receipt_path, receipt), 0)["disagreements"] == 1
    merged = read(result_path)
    assert merged["overall_status"] == "FAIL"
    assert merged["checks"][0]["judge_status"] == "PASS"
    assert merged["checks"][0]["effective_status"] == "FAIL"
    second = {**receipt, "judge": {**receipt["judge"], "session_id": "judge-two"},
              "decisions": [{**receipt["decisions"][0], "status": "FAIL"}, receipt["decisions"][1]]}
    second_result = tmp_path / "judge-two.json"
    finalize(write(receipt_path, second), 0, destination=second_result)
    page = tmp_path / "judge.html"
    report(page, eval_path, extra=("--judge-results", second_result))
    text = page.read_text(encoding="utf-8")
    assert text.index('id="judge-differences"') < text.index("硬判 FAIL / 裁判 PASS")
    assert "同一证据包裁判分歧" in text
