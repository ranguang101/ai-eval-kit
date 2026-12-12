"""Read an evaluation and verify its companion evidence when available."""

from dataclasses import dataclass
from pathlib import Path

from .contracts import ProtocolError, decode_json, json_bytes, sha256, validate
from .evaluator import load_evidence, read_run, summarize
from .runner import ALIGNMENT_KEYS


@dataclass
class ReviewRecord:
    path: Path
    evaluation: dict
    eval_sha256: str

    def evidence(self):
        run_path = self.path.with_name("run.json")
        run, digest = read_run(run_path)
        if digest != self.evaluation["run_sha256"]:
            raise ProtocolError("Companion run SHA-256 differs from evaluation")
        for key in (*ALIGNMENT_KEYS, "target_exit_code", "parent_run_id"):
            if run.get(key) != self.evaluation.get(key):
                raise ProtocolError(f"Companion run differs on {key}")
        return run, load_evidence(run_path, run)


def evidence_snapshot_digest(run):
    return sha256(json_bytes(run["artifacts"], sort_keys=True))


def read_evaluation(path):
    path = path.resolve()
    raw = path.read_bytes()
    evaluation = decode_json(raw)
    validate("eval_result", evaluation)
    identifiers = [check["check_id"] for check in evaluation["checks"]]
    if len(identifiers) != len(set(identifiers)):
        raise ProtocolError("Duplicate check_id in evaluation")
    if evaluation["overall_status"] != summarize(evaluation["checks"]) or any(
        (check["status"] == "N/A") != (check["applicability"] == "not_applicable")
        for check in evaluation["checks"]
    ):
        raise ProtocolError("Evaluation status conflicts with its check results")
    return ReviewRecord(path, evaluation, sha256(raw))
