"""Evaluate independently specified checks against digest-bound observations."""

from .contracts import (
    ProtocolError, decode_json, observation_binding_digest, path_within,
    publish_json, read_spec, run_record_digest, sha256, validate,
)
from .runner import ALIGNMENT_KEYS, safe_output

STATUSES = ("PASS", "FAIL", "INCONCLUSIVE", "N/A")
CANDIDATE_DETAILS = "candidate details: rule ID, file path, line number and code reference"


def summarize(checks):
    required = [check["status"] for check in checks if check["tier"] == "must_have" and
                check["applicability"] == "applicable"]
    if "FAIL" in required:
        return "FAIL"
    if "INCONCLUSIVE" in required:
        return "INCONCLUSIVE"
    return "PASS" if required else "NO_APPLICABLE_CHECKS"


def load_evidence(run_path, run):
    selected = {}
    seen = set()
    for artifact in run["artifacts"]:
        path = path_within(run_path.parent, artifact["path"])
        if path in seen:
            raise ProtocolError(f"Duplicate artifact path: {artifact['path']}")
        seen.add(path)
        if artifact["run_id"] != run["run_id"] or artifact["input_sha256"] != run["input_sha256"]:
            raise ProtocolError(f"Artifact belongs to another run or input: {artifact['path']}")
        data = path.read_bytes()
        digest = sha256(data)
        if digest != artifact["sha256"]:
            raise ProtocolError(f"Artifact digest mismatch: {artifact['path']}")
        kind = artifact["type"]
        if kind in ("source", "observation"):
            if kind in selected:
                raise ProtocolError(f"Duplicate {kind} artifact")
            selected[kind] = (artifact, data)
    if selected.keys() != {"source", "observation"}:
        raise ProtocolError("Run requires exactly one source and one observation artifact")
    source_artifact, source = selected["source"]
    observation_artifact, raw_observation = selected["observation"]
    if source_artifact["sha256"] != run["input_sha256"] or source_artifact["coverage"] != "full":
        raise ProtocolError("Source artifact does not prove the run input")
    observation = decode_json(raw_observation)
    if not isinstance(observation, dict) or any(
        type(observation.get(key)) is not type(run[key]) or observation[key] != run[key]
        for key in ("run_id", "case_id", "spec_sha256", "target_revision", "input_sha256", "target_exit_code")
    ):
        raise ProtocolError("Observation does not match run identity, case, version, input or exit code")
    if observation.get("run_binding_sha256") != observation_binding_digest(run):
        raise ProtocolError("Observation binding digest does not match the run record")
    if observation_artifact["coverage"] == "full" and observation.get("execution_status") != "COMPLETED":
        raise ProtocolError("Full observation must describe a completed target execution")
    return source_artifact, source.decode("utf-8").splitlines(), observation_artifact, observation


def _candidate_matches(candidates, match):
    matches = []
    incomplete = False
    for candidate in candidates:
        if not isinstance(candidate, dict) or not isinstance(candidate.get("rule_id"), str):
            incomplete = True
            continue
        if candidate["rule_id"] != match["rule_id"]:
            continue
        references = candidate.get("references")
        if not isinstance(references, list) or not references:
            incomplete = True
            continue
        for reference in references:
            if (
                not isinstance(reference, dict)
                or not isinstance(reference.get("path"), str)
                or type(reference.get("line")) is not int
                or reference["line"] < 1
            ):
                incomplete = True
                continue
            if reference["path"] == match["path"] and reference["line"] == match["line"]:
                matches.append(reference)
    return matches, incomplete


def _check(check, case, evidence):
    source, lines, artifact, observation = evidence
    kind = check["kind"]
    result = {
        "check_id": check["check_id"], "tier": check["tier"], "dimension": check["dimension"],
        "applicability": "applicable", "status": "PASS", "observed": None, "expected": None,
        "evidence_refs": [], "missing_evidence": [], "failure_signature": None,
    }
    condition = check.get("applicability")
    if condition is not None:
        fact = condition["fact"]
        if fact not in case["facts"]:
            return _finish(result, "INCONCLUSIVE", None, condition, missing=[f"applicability fact: {fact}"])
        if case["facts"][fact] != condition["equals"]:
            result["applicability"] = "not_applicable"
            return _finish(result, "N/A", {fact: case["facts"][fact]}, condition)

    if kind == "source_integrity":
        return _finish(result, "PASS", source["sha256"], case["input"]["sha256"], [source["path"]])

    observed_refs = [artifact["path"]]
    full = artifact["coverage"] == "full"
    candidates = observation.get("candidates")
    if kind == "coverage":
        complete = full and isinstance(candidates, list)
        return _finish(
            result, "PASS" if complete else "INCONCLUSIVE", artifact["coverage"], check["required_coverage"],
            observed_refs, [] if complete else [CANDIDATE_DETAILS],
        )

    match = check["match"]
    expected = {"match": match}
    if kind == "candidate_presence":
        expected["present"] = check["present"]
    if not full or not isinstance(candidates, list):
        return _finish(
            result, "INCONCLUSIVE", {"coverage": artifact["coverage"]}, expected,
            observed_refs, [CANDIDATE_DETAILS],
        )

    matches, incomplete = _candidate_matches(candidates, match)
    if not matches and incomplete:
        return _finish(result, "INCONCLUSIVE", [], expected, observed_refs, [CANDIDATE_DETAILS])
    if kind == "candidate_presence":
        return _finish(result, "PASS" if bool(matches) == check["present"] else "FAIL",
                       matches, expected, observed_refs)

    # Presence owns the missing-candidate verdict; alignment needs a citation.
    if not matches:
        return _finish(result, "INCONCLUSIVE", [], expected, observed_refs, [CANDIDATE_DETAILS])
    line = match["line"]
    marker = match["source_contains"]
    snippets = [reference.get("snippet") for reference in matches]
    actual = lines[line - 1] if line <= len(lines) else None
    observed = {"path": match["path"], "line": line, "source_line": actual, "citations": snippets}
    refs = [*observed_refs, f"{source['path']}#L{line}"]
    if all(not isinstance(snippet, str) or not snippet.strip() for snippet in snippets):
        return _finish(result, "INCONCLUSIVE", observed, expected, refs, ["cited source snippet"])
    aligned = actual is not None and any(
        isinstance(snippet, str) and marker in snippet and snippet.strip() in actual
        for snippet in snippets
    )
    return _finish(result, "PASS" if aligned else "FAIL", observed, expected, refs)


def _finish(result, status, observed, expected, refs=(), missing=()):
    result.update(status=status, observed=observed, expected=expected, evidence_refs=list(refs),
                  missing_evidence=list(missing))
    if status in ("FAIL", "INCONCLUSIVE"):
        result["failure_signature"] = f"{result['check_id']}:{status}"
    return result


def read_run(run_path):
    run_bytes = run_path.read_bytes()
    run = decode_json(run_bytes)
    validate("run_record", run)
    if run["record_sha256"] != run_record_digest(run):
        raise ProtocolError("Run record digest mismatch")
    return run, sha256(run_bytes)


def evaluate(spec_path, run_path, out=None):
    run_path = run_path.resolve()
    spec, spec_digest = read_spec(spec_path)
    run, run_digest = read_run(run_path)
    case = spec["cases"].get(run["case_id"])
    if case is None:
        raise ProtocolError("Run case is absent from the Spec")
    expected_identity = {
        "spec_id": spec["spec_id"], "spec_version": spec["spec_version"], "spec_sha256": spec_digest,
        "target_id": spec["target"]["target_id"], "target_revision": spec["target"]["target_revision"],
        "input_sha256": case["input"]["sha256"],
    }
    for key, expected in expected_identity.items():
        if run[key] != expected:
            raise ProtocolError(f"Run and Spec disagree on {key}")

    evidence = load_evidence(run_path, run)
    checks = [_check(check, case, evidence) for check in case["checks"]]
    counts = {
        tier: {status: sum(check["tier"] == tier and check["status"] == status for check in checks)
               for status in STATUSES}
        for tier in ("must_have", "nice_to_have")
    }
    first = next((check for check in checks if check["status"] in ("FAIL", "INCONCLUSIVE")), None)
    divergence = None
    if first is not None:
        divergence = {
            "check_id": first["check_id"], "status": first["status"],
            "observed_location": {"evidence_refs": first["evidence_refs"], "observed": first["observed"]},
            "root_cause_hypothesis": None,
        }
    result = {
        **{key: run[key] for key in ALIGNMENT_KEYS},
        "run_sha256": run_digest,
        "overall_status": summarize(checks), "target_exit_code": run["target_exit_code"], "checks": checks,
        "must_have_counts": counts["must_have"], "nice_to_have_counts": counts["nice_to_have"],
        "first_observable_divergence": divergence,
    }
    if "parent_run_id" in run:
        result["parent_run_id"] = run["parent_run_id"]
    destination = safe_output(out if out is not None else run_path.with_name("eval.json"))
    publish_json(destination, "eval_result", result)
    return result
