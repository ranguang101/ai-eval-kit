"""Collect one side of the target's native replay without importing it."""

import os
from pathlib import Path

from ..contracts import ProtocolError, decode_json, path_within

VERSION = "1.0"
DEFAULT_ROOT = Path("D:/android-gerrit-stability-review")


def root_path():
    return Path(os.environ.get("EVALKIT_STABILITY_ROOT", DEFAULT_ROOT)).resolve()


def command(root, output):
    default_python = root / ".venv" / "Scripts" / "python.exe"
    python = Path(os.environ.get("EVALKIT_STABILITY_PYTHON", default_python)).resolve()
    script = path_within(root, "scripts/replay_diff.py")
    return [str(python), "-X", "utf8", "-B", str(script), "--output", str(output), "--quiet"]


def collect(options, raw_path, input_sha256, exit_code):
    try:
        return _collect(options, raw_path, input_sha256)
    except (ValueError, KeyError, TypeError, AttributeError) as exc:
        if exit_code == 0:
            raise
        # A failing target can leave an incomplete report. Preserve its exit
        # code and raw evidence without treating that report as observations.
        return {"side": options["side"]}, {
            "execution_status": "UNAVAILABLE", "collection_error": str(exc),
        }, "unknown"


def _collect(options, raw_path, input_sha256):
    if not raw_path.is_file():
        raise ProtocolError("Target did not produce native JSON")

    data = decode_json(raw_path.read_bytes())
    side = options["side"]
    samples = [sample for sample in data["diff_samples"] if sample["sample_id"] == options["sample_id"]]
    if len(samples) != 1 or samples[0]["raw_sha256"] != input_sha256:
        raise ProtocolError("Native sample is missing, duplicated or has a different input digest")
    sample = samples[0]
    execution = sample[side]
    detector_key = "old_detector" if side == "old_execution" else "new_detector"
    detector = {"side": side, **data[detector_key]}
    observation = {"execution_status": execution["execution_status"], "hit": execution.get("hit")}
    findings = execution.get("findings")
    if isinstance(findings, list):
        observation["finding_count"] = len(findings)
    if options["capture"] == "partial":
        return detector, observation, "partial"
    if execution["execution_status"] != "COMPLETED" or not isinstance(findings, list):
        return detector, observation, "unknown"

    candidates = []
    for finding in findings:
        refs = finding.get("evidence_refs")
        candidates.append({
            "rule_id": finding.get("rule_id"),
            "references": [
                {"path": ref.get("file"), "line": ref.get("line"), "snippet": ref.get("code_snippet")}
                for ref in refs
            ] if isinstance(refs, list) else None,
        })
    observation["candidates"] = candidates
    return detector, observation, "full"


def validate_options(options):
    if (
        not isinstance(options.get("sample_id"), str) or not options["sample_id"]
        or options.get("side") not in ("old_execution", "new_execution")
        or options.get("capture") not in ("full", "partial")
    ):
        raise ProtocolError("Invalid stability replay adapter options")
