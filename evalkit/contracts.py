"""Version 1 JSON contracts and immutable publication."""

import hashlib
import json
import os
import tempfile
from contextlib import contextmanager
from functools import lru_cache
from importlib.resources import files
from pathlib import Path

from jsonschema import Draft202012Validator


class ProtocolError(ValueError):
    """Invalid input, evidence or output contract."""


def sha256(data):
    return hashlib.sha256(data).hexdigest()


def _unique_object(pairs):
    obj = {}
    for key, value in pairs:
        if key in obj:
            raise ProtocolError(f"Duplicate JSON key: {key}")
        obj[key] = value
    return obj


def _invalid_constant(value):
    raise ProtocolError(f"Invalid JSON number: {value}")


def _finite_float(value):
    number = float(value)
    if not -float("inf") < number < float("inf"):
        raise ProtocolError(f"Non-finite JSON number: {value}")
    return number


def decode_json(data):
    return json.loads(
        data.decode("utf-8"), object_pairs_hook=_unique_object,
        parse_constant=_invalid_constant, parse_float=_finite_float,
    )


def json_bytes(data, *, sort_keys=False):
    return json.dumps(
        data, ensure_ascii=False, allow_nan=False, separators=(",", ":"), sort_keys=sort_keys,
    ).encode("utf-8")


def run_record_digest(record):
    body = {key: value for key, value in record.items() if key != "record_sha256"}
    return sha256(json_bytes(body, sort_keys=True))


def observation_binding_digest(record):
    # The observation binds the run body and artifact index. Omit the
    # observation's own digest to avoid a circular dependency.
    artifacts = [
        {key: value for key, value in item.items() if key != "sha256"}
        if item["type"] == "observation" else item
        for item in record["artifacts"]
    ]
    return run_record_digest({**record, "artifacts": artifacts})


@lru_cache
def _validator(name):
    path = files("evalkit").joinpath("schemas", f"{name}.schema.json")
    if not path.is_file():
        path = Path(__file__).resolve().parent.parent / "schemas" / f"{name}.schema.json"
    schema = decode_json(path.read_bytes())
    Draft202012Validator.check_schema(schema)
    return Draft202012Validator(schema)


def validate(name, data):
    error = next(_validator(name).iter_errors(data), None)
    if error is not None:
        location = ".".join(map(str, error.absolute_path)) or "<root>"
        raise ProtocolError(f"{name} at {location}: {error.message}")


def read_spec(path):
    raw = path.read_bytes()
    spec = decode_json(raw)
    validate("spec", spec)
    for case in spec["cases"].values():
        for checks in (case["checks"], case.get("semantic_checks", [])):
            identifiers = [check["check_id"] for check in checks]
            if len(identifiers) != len(set(identifiers)):
                raise ProtocolError("Duplicate check_id in case")
    return spec, sha256(raw)


def path_within(root, relative):
    local = Path(relative)
    if local.is_absolute() or local.anchor or ".." in local.parts:
        raise ProtocolError(f"Expected a contained relative path: {relative}")
    path = (root / local).resolve()
    if path == root or not path.is_relative_to(root):
        raise ProtocolError(f"Path escapes its root: {relative}")
    return path


@contextmanager
def exclusive_path(path):
    # The exclusive sidecar serializes evalkit writers to a shared destination.
    lock = path.with_name(f".{path.name}.evalkit-lock")
    with lock.open("xb"):
        pass
    try:
        if os.path.lexists(path):
            raise ProtocolError(f"Refusing to overwrite {path}")
        yield
    finally:
        lock.unlink()


def publish_bytes(path, data, check=None):
    with exclusive_path(path):
        temporary = None
        try:
            with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as stream:
                temporary = Path(stream.name)
                stream.write(data)
                stream.flush()
                os.fsync(stream.fileno())
            if check is not None:
                check(temporary.read_bytes())
            if os.path.lexists(path):
                raise ProtocolError(f"Refusing to overwrite {path}")
            os.replace(temporary, path)
        finally:
            if temporary is not None:
                temporary.unlink(missing_ok=True)


def publish_json(path, name, data):
    publish_bytes(path, json_bytes(data) + b"\n", lambda raw: validate(name, decode_json(raw)))
