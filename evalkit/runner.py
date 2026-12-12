"""Execute an adapter in an isolated output directory and publish evidence."""

import os
import subprocess
import time
from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4

from .adapters import stability_replay
from .contracts import (
    ProtocolError, exclusive_path, json_bytes, observation_binding_digest, path_within,
    publish_json, read_spec, run_record_digest, sha256,
)

ADAPTERS = {"stability_replay": stability_replay}
ALIGNMENT_KEYS = (
    "schema_version", "run_id", "case_id", "spec_id", "spec_version",
    "spec_sha256", "target_id", "target_revision", "input_sha256", "actors",
)


def safe_output(path):
    resolved = path.resolve()
    old_discussion = Path("C:/Users/admin/Desktop/aioutput/agent讨论")
    protected = (
        stability_replay.DEFAULT_ROOT, stability_replay.root_path(), Path("D:/agent-test-workbench"),
        old_discussion / "一期", old_discussion / "二期",
    )
    if any(resolved.is_relative_to(root.resolve()) for root in protected):
        raise ProtocolError(f"Output is inside a read-only directory: {resolved}")
    return resolved


def _git(root, *args):
    return subprocess.run(
        ["git", "--no-optional-locks", "-C", str(root), *args],
        check=True, capture_output=True, timeout=60,
    ).stdout


def source_state(root):
    revision = _git(root, "rev-parse", "HEAD").decode("ascii").strip()
    status = _git(root, "status", "--porcelain=v1", "-z", "--untracked-files=all")
    tracked = _git(root, "ls-files", "-z").decode("utf-8").split("\0")
    hashes = {}
    for relative in filter(None, tracked):
        path = path_within(root, relative)
        hashes[relative] = sha256(path.read_bytes()) if path.is_file() else None
    # Include ignored files and bytecode additions in the workspace inventory.
    inventory = {}
    for directory, dirs, names in os.walk(root):
        if Path(directory) == root:
            dirs[:] = [name for name in dirs if name != ".git"]
        for name in dirs + names:
            path = Path(directory) / name
            state = path.lstat()
            inventory[str(path.relative_to(root))] = (state.st_mode, state.st_size, state.st_mtime_ns)
    return revision, status, hashes, inventory


def actors_for(args):
    defaults = {
        "host": "unknown", "host_version": "unknown", "model_identity": "unknown",
        "session_id": "unknown", "identity_source": "missing", "isolation_mode": "unknown",
        "session_reset": None, "environment_reset": None, "cache_used": None,
        "execution_mode": args.execution_mode,
    }
    return [
        {
            **defaults, "role": "driver", "host": args.host, "host_version": args.host_version,
            "model_identity": args.model, "session_id": args.session_id,
            "identity_source": args.identity_source, "isolation_mode": args.isolation_mode,
            "session_reset": args.session_reset, "environment_reset": args.environment_reset,
            "cache_used": args.cache_used,
        },
        {**defaults, "role": "target_model", "model_identity": "N/A"},
        {**defaults, "role": "judge"},
    ]


def _target_environment(run_dir):
    environment = {
        key: value for key, value in os.environ.items()
        if not key.upper().startswith("PYTHON")
    }
    environment.update(
        PYTHONDONTWRITEBYTECODE="1", PYTHONNOUSERSITE="1",
        TMP=str(run_dir), TEMP=str(run_dir), TMPDIR=str(run_dir),
    )
    return environment


def execute(args, *, parent_run_id=None, expected_spec_sha256=None):
    spec, spec_digest = read_spec(args.spec)
    if expected_spec_sha256 is not None and spec_digest != expected_spec_sha256:
        raise ProtocolError("Spec changed before replay started")
    case = spec["cases"].get(args.case)
    if case is None:
        raise ProtocolError(f"Unknown case: {args.case}")
    target = spec["target"]
    if target["adapter"] not in ADAPTERS:
        raise ProtocolError(f"Unknown adapter: {target['adapter']}")
    adapter = ADAPTERS[target["adapter"]]
    options = case["adapter_options"]
    adapter.validate_options(options)
    root = adapter.root_path()
    run_dir = safe_output(args.run_dir)
    source = path_within(root, case["input"]["path"])
    run_dir.mkdir(parents=True, exist_ok=True)
    lease = run_dir / "execution"
    with exclusive_path(lease):
        lock_name = f".{lease.name}.evalkit-lock"
        if any(path.name != lock_name for path in run_dir.iterdir()):
            raise ProtocolError(f"Run directory must be empty: {run_dir}")
        return _execute_in_dir(args, spec, spec_digest, case, adapter, root, source, run_dir, parent_run_id)


def _execute_in_dir(args, spec, spec_digest, case, adapter, root, source, run_dir, parent_run_id):
    target = spec["target"]
    before = source_state(root)
    revision, git_status, _, _ = before
    if revision != target["target_revision"] or any(
        entry and not entry.startswith(b"?? ") for entry in git_status.split(b"\0")
    ):
        raise ProtocolError("Target checkout does not match the clean tracked revision in the Spec")
    source_bytes = source.read_bytes()
    source_digest = sha256(source_bytes)
    if source_digest != case["input"]["sha256"]:
        raise ProtocolError("Target input digest does not match the Spec")

    run_id = uuid4().hex
    artifacts = []
    options = case["adapter_options"]
    control = run_dir / "control"
    control.mkdir()
    raw = control / "native.json"
    argv = adapter.command(root, raw)
    started_at = datetime.now(UTC).isoformat()
    clock = time.monotonic()
    try:
        process = subprocess.run(
            argv, cwd=control, env=_target_environment(control), stdin=subprocess.DEVNULL,
            capture_output=True, timeout=60,
        )
    finally:
        if source_state(root) != before:
            raise ProtocolError("Read-only target changed during execution")
    ended_at = datetime.now(UTC).isoformat()
    duration_ms = int((time.monotonic() - clock) * 1000)
    detector, observation, coverage = adapter.collect(options, raw, source_digest, process.returncode)
    observation.update(
        run_id=run_id, case_id=args.case, spec_sha256=spec_digest,
        target_revision=revision, input_sha256=source_digest, target_exit_code=process.returncode,
    )

    def artifact_entry(kind, path, collected_from, scope="full"):
        return {
            "type": kind, "path": path.relative_to(run_dir).as_posix(),
            "source": collected_from, "coverage": scope, "run_id": run_id, "input_sha256": source_digest,
        }

    def record(kind, path, collected_from):
        artifacts.append({
            **artifact_entry(kind, path, collected_from), "sha256": sha256(path.read_bytes()),
        })

    source_copy = run_dir / "input.utf8"
    source_copy.write_bytes(source_bytes)
    record("source", source_copy, case["input"]["path"])
    observed = run_dir / "observation.json"
    observation_entry = artifact_entry("observation", observed, f"{target['adapter']}:collector", coverage)
    artifacts.append(observation_entry)
    for name in ("stdout", "stderr"):
        path = control / f"{name}.log"
        path.write_bytes(getattr(process, name))
        if options["capture"] == "full":
            record(name, path, "target_process")
    if options["capture"] == "full" and raw.is_file():
        record("native_output", raw, "target_process")

    result = {
        "schema_version": "1.0", "run_id": run_id, "case_id": args.case,
        "spec_id": spec["spec_id"], "spec_version": spec["spec_version"], "spec_sha256": spec_digest,
        "target_id": target["target_id"], "target_revision": revision, "input_sha256": source_digest,
        "actors": actors_for(args), "artifacts": artifacts, "target_exit_code": process.returncode,
        "execution_status": "completed" if process.returncode == 0 else "nonzero_exit",
        "detector": detector,
        "execution": {
            "argv": argv, "cwd": str(control), "adapter_version": adapter.VERSION,
            "started_at": started_at, "ended_at": ended_at, "duration_ms": duration_ms,
        },
    }
    if parent_run_id is not None:
        result["parent_run_id"] = parent_run_id
    observation["run_binding_sha256"] = observation_binding_digest(result)
    observation_bytes = json_bytes(observation) + b"\n"
    observed.write_bytes(observation_bytes)
    observation_entry["sha256"] = sha256(observation_bytes)
    result["record_sha256"] = run_record_digest(result)
    publish_json(run_dir / "run.json", "run_record", result)
    return result
