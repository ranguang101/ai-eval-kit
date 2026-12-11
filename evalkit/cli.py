"""The single-line JSON CLI shared by console script and python -m."""

import argparse
import subprocess
import sys
from pathlib import Path

from .contracts import ProtocolError, json_bytes
from .evaluator import evaluate
from .runner import execute


class Parser(argparse.ArgumentParser):
    def error(self, message):
        raise ProtocolError(message)

    def print_help(self, file=None):
        super().print_help(file or sys.stderr)


def boolean(value):
    if value.lower() in ("true", "false"):
        return value.lower() == "true"
    raise argparse.ArgumentTypeError("expected true or false")


def build_parser():
    parser = Parser(prog="evalkit")
    commands = parser.add_subparsers(dest="command", required=True)
    run = commands.add_parser("run", help="Execute a Spec case and collect evidence")
    run.add_argument("--spec", type=Path, required=True)
    run.add_argument("--case", required=True)
    run.add_argument("--run-dir", type=Path, required=True)
    for option in ("host", "host-version", "model", "session-id", "isolation-mode"):
        run.add_argument(f"--{option}", default="unknown")
    run.add_argument("--identity-source", choices=("host_observed", "self_reported", "missing"), default="missing")
    for option in ("session-reset", "environment-reset", "cache-used"):
        run.add_argument(f"--{option}", type=boolean)
    run.add_argument("--execution-mode", choices=("fresh", "replay"), default="fresh")

    evaluation = commands.add_parser("evaluate", help="Evaluate a run against the independent Spec")
    evaluation.add_argument("--spec", type=Path, required=True)
    evaluation.add_argument("--run", type=Path, required=True)
    evaluation.add_argument("--out", type=Path)
    for name in ("report", "replay", "judge-prepare", "judge-finalize"):
        commands.add_parser(name, help="Reserved for P3-C2")
    return parser


def _emit(data):
    sys.stdout.buffer.write(json_bytes(data) + b"\n")


def main(argv=None):
    try:
        args = build_parser().parse_args(argv)
        if args.command == "run":
            run = execute(args)
            _emit({key: run[key] for key in ("run_id", "case_id", "target_exit_code")})
            return 0
        if args.command == "evaluate":
            result = evaluate(args.spec, args.run, args.out)
            _emit({key: result[key] for key in ("run_id", "case_id", "overall_status")})
            return 1 if result["overall_status"] == "FAIL" else 0
        raise ProtocolError(f"{args.command} is reserved for P3-C2")
    except (ValueError, OSError, KeyError, TypeError, AttributeError, subprocess.SubprocessError) as exc:
        print(f"evalkit: {exc}", file=sys.stderr)
        _emit({"error": "protocol_or_execution_error"})
        return 2
