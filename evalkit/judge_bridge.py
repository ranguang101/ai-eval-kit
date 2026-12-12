"""Prepare blind local requests and validate externally supplied judgments."""

from .contracts import ProtocolError, decode_json, json_bytes, publish_json, read_spec, sha256, validate
from .review_data import read_evaluation
from .runner import safe_output

LINK_KEYS = ("run_id", "case_id", "spec_sha256")


def _digest(value):
    return sha256(json_bytes(value, sort_keys=True))


def _request_digest(request):
    return _digest({key: value for key, value in request.items() if key != "request_sha256"})


def _bundle_digest(items):
    return _digest([{"check_id": item["check_id"], "evidence": item["evidence"]} for item in items])


def prepare(spec_path, evaluation_path, out):
    spec, digest = read_spec(spec_path)
    record = read_evaluation(evaluation_path)
    result = record.evaluation
    if digest != result["spec_sha256"]:
        raise ProtocolError("Judge Spec digest does not match the evaluation")
    case = spec["cases"][result["case_id"]]
    if (
        spec["spec_id"] != result["spec_id"] or spec["spec_version"] != result["spec_version"]
        or any(spec["target"][key] != result[key] for key in ("target_id", "target_revision"))
        or case["input"]["sha256"] != result["input_sha256"]
    ):
        raise ProtocolError("Judge Spec does not match the evaluated case")
    semantic = case.get("semantic_checks", [])
    if not semantic:
        raise ProtocolError("No semantic checks are enabled for this case")
    _, (_, lines, observation_artifact, observation) = record.evidence()
    evidence = {
        "source": "\n".join(lines),
        "observation": json_bytes({
            "coverage": observation_artifact["coverage"],
            **{key: observation[key] for key in ("execution_status", "candidates") if key in observation},
        }).decode("utf-8"),
    }
    items = [
        {"check_id": item["check_id"], "clause": item["clause"], "evidence": [
            {"artifact_type": kind, "text": evidence[kind]} for kind in item["evidence"]
        ]}
        for item in semantic
    ]
    request = {
        "schema_version": "1.0", **{key: result[key] for key in LINK_KEYS},
        "run_sha256": result["run_sha256"], "eval_sha256": record.eval_sha256,
        "items": items, "evidence_bundle_sha256": _bundle_digest(items),
    }
    request["request_sha256"] = _request_digest(request)
    publish_json(safe_output(out), "judge_request", request)
    return request


def finalize(request_path, receipt_path, evaluation_path, out):
    request = decode_json(request_path.read_bytes())
    validate("judge_request", request)
    if (
        _request_digest(request) != request["request_sha256"]
        or _bundle_digest(request["items"]) != request["evidence_bundle_sha256"]
    ):
        raise ProtocolError("Judge request or evidence bundle digest mismatch")
    raw_receipt = receipt_path.read_bytes()
    receipt = decode_json(raw_receipt)
    validate("judge_receipt", receipt)
    for key in (*LINK_KEYS, "request_sha256", "evidence_bundle_sha256"):
        if request[key] != receipt[key]:
            raise ProtocolError(f"Judge receipt differs on {key}")
    record = read_evaluation(evaluation_path)
    evaluation = record.evaluation
    if request["eval_sha256"] != record.eval_sha256 or any(
        request[key] != evaluation[key] for key in (*LINK_KEYS, "run_sha256")
    ):
        raise ProtocolError("Judge request does not belong to this evaluation")
    record.evidence()
    requested = [item["check_id"] for item in request["items"]]
    decisions = {item["check_id"]: item for item in receipt["decisions"]}
    if (
        len(requested) != len(set(requested)) or len(decisions) != len(receipt["decisions"])
        or decisions.keys() != set(requested)
    ):
        raise ProtocolError("Judge decisions must cover each requested check exactly once")
    hard = {item["check_id"]: item["status"] for item in evaluation["checks"]}
    checks = []
    for check_id in requested:
        verdict = decisions[check_id]["status"]
        hard_status = hard.get(check_id)
        checks.append({
            "check_id": check_id, "hard_status": hard_status, "judge_status": verdict,
            "effective_status": "FAIL" if hard_status == "FAIL" else verdict,
            "disagreement": hard_status in ("PASS", "FAIL") and hard_status != verdict,
            "reason": decisions[check_id]["reason"],
        })
    result = {
        **{key: receipt[key] for key in (
            "schema_version", *LINK_KEYS, "request_sha256", "evidence_bundle_sha256", "judge",
        )},
        "run_sha256": request["run_sha256"], "eval_sha256": record.eval_sha256,
        "receipt_sha256": sha256(raw_receipt), "overall_status": evaluation["overall_status"], "checks": checks,
    }
    publish_json(safe_output(out), "judge_result", result)
    return result
