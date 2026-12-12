"""Read a browser-exported review draft and start a linked evaluation."""

from datetime import datetime
from pathlib import Path

from .contracts import ProtocolError, decode_json, read_spec, sha256, validate
from .evaluator import evaluate
from .review_data import evidence_snapshot_digest, read_evaluation
from .runner import execute

DRAFT_KEYS = (
    "run_id", "case_id", "spec_id", "spec_sha256", "target_id",
    "target_revision", "input_sha256", "run_sha256",
)


def read_draft(path):
    envelope = decode_json(path.read_bytes())
    validate("draft", envelope)
    payload = envelope["payload_json"].encode("utf-8")
    if sha256(payload) != envelope["draft_sha256"]:
        raise ProtocolError("Draft digest mismatch")
    draft = decode_json(payload)
    validate("draft_payload", draft)
    if datetime.fromisoformat(draft["reviewed_at"]).utcoffset() is None:
        raise ProtocolError("Review timestamp requires a timezone")
    return draft


def replay(args):
    draft = read_draft(args.draft)
    original = read_evaluation(Path(draft["eval_path"]))
    if original.eval_sha256 != draft["eval_sha256"] or any(
        original.evaluation[key] != draft[key] for key in DRAFT_KEYS
    ):
        raise ProtocolError("Draft does not match the original evaluation")
    run, _ = original.evidence()
    if evidence_snapshot_digest(run) != draft["evidence_snapshot_sha256"]:
        raise ProtocolError("Draft evidence snapshot mismatch")
    checks = {check["check_id"]: check for check in original.evaluation["checks"]}
    seen = set()
    for review in draft["reviews"]:
        check_id = review["check_id"]
        check = checks.get(check_id)
        if (
            check is None or check_id in seen or review["automatic_status"] != check["status"]
            or review["expected"] != check["expected"]
        ):
            raise ProtocolError("Draft reviews are duplicated or differ from original checks")
        seen.add(check_id)

    if args.spec is None:
        if draft["spec_path"] is None:
            raise ProtocolError("Specify --spec for this draft")
        args.spec = Path(draft["spec_path"])
    spec, digest = read_spec(args.spec)
    case = spec["cases"].get(draft["case_id"])
    target = spec["target"]
    if (
        case is None or spec["spec_id"] != draft["spec_id"] or target["target_id"] != draft["target_id"]
        or target["target_revision"] != draft["target_revision"] or case["input"]["sha256"] != draft["input_sha256"]
    ):
        raise ProtocolError("Replay Spec does not match the frozen case, target revision and input")
    args.case = draft["case_id"]
    args.execution_mode = "replay"
    args.run_dir = args.run_dir.resolve()
    execute(args, parent_run_id=draft["run_id"], expected_spec_sha256=digest)
    result = evaluate(args.spec, args.run_dir / "run.json")
    return result, digest != draft["spec_sha256"]
