"""The single-line JSON CLI shared by console script and python -m."""

import argparse
import subprocess
import sys
from pathlib import Path

from .contracts import ProtocolError, json_bytes
from .draft import replay
from .evaluator import evaluate
from .judge_bridge import finalize, prepare
from .reporter import report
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


def _host_arguments(command):
    for option in ("host", "host-version", "model", "session-id", "isolation-mode"):
        command.add_argument(f"--{option}", default="unknown")
    command.add_argument(
        "--identity-source", choices=("host_observed", "self_reported", "missing"), default="missing",
    )
    for option in ("session-reset", "environment-reset", "cache-used"):
        command.add_argument(f"--{option}", type=boolean)
    command.add_argument("--execution-mode", choices=("fresh", "replay"), default="fresh")


def build_parser():
    parser = Parser(prog="evalkit")
    commands = parser.add_subparsers(dest="command", required=True)
    run = commands.add_parser("run", help="Execute a Spec case and collect evidence")
    run.add_argument("--spec", type=Path, required=True)
    run.add_argument("--case", required=True)
    run.add_argument("--run-dir", type=Path, required=True)
    _host_arguments(run)

    evaluation = commands.add_parser("evaluate", help="Evaluate a run against the independent Spec")
    evaluation.add_argument("--spec", type=Path, required=True)
    evaluation.add_argument("--run", type=Path, required=True)
    evaluation.add_argument("--out", type=Path)
    review = commands.add_parser("report", help="Build an offline review from evaluations")
    review.add_argument("--records", nargs="+", type=Path, required=True)
    review.add_argument("--output", type=Path, required=True)
    review.add_argument("--seed", type=int)
    review.add_argument("--spec", action="append", type=Path, default=[])
    review.add_argument("--judge-results", nargs="+", type=Path, default=[])

    rerun = commands.add_parser("replay", help="Run a reviewed case in a new directory")
    rerun.add_argument("--draft", type=Path, required=True)
    rerun.add_argument("--run-dir", type=Path, required=True)
    rerun.add_argument("--spec", type=Path)
    _host_arguments(rerun)

    question = commands.add_parser("judge-prepare", help="Write a blind semantic review request")
    question.add_argument("--spec", type=Path, required=True)
    question.add_argument("--eval", type=Path, required=True)
    question.add_argument("--out", type=Path)

    answer = commands.add_parser("judge-finalize", help="Validate and record a semantic review receipt")
    answer.add_argument("--request", type=Path, required=True)
    answer.add_argument("--receipt", type=Path, required=True)
    answer.add_argument("--eval", type=Path, required=True)
    answer.add_argument("--out", type=Path)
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
        if args.command == "report":
            _emit(report(args.records, args.output, seed=args.seed, spec_paths=args.spec, judge_paths=args.judge_results))
        elif args.command == "replay":
            result, changed = replay(args)
            _emit({
                **{key: result[key] for key in ("run_id", "case_id", "overall_status", "parent_run_id")},
                "spec_changed": changed,
            })
            return 1 if result["overall_status"] == "FAIL" else 0
        elif args.command == "judge-prepare":
            result = prepare(args.spec, args.eval, args.out or args.eval.with_name("judge_request.json"))
            _emit({key: result[key] for key in ("run_id", "request_sha256", "evidence_bundle_sha256")})
        elif args.command == "judge-finalize":
            result = finalize(
                args.request, args.receipt, args.eval, args.out or args.eval.with_name("judge_result.json"),
            )
            _emit({"run_id": result["run_id"], "disagreements": sum(check["disagreement"] for check in result["checks"])})
        return 0
    except (ValueError, OSError, KeyError, TypeError, AttributeError, subprocess.SubprocessError) as exc:
        print(f"evalkit: {exc}", file=sys.stderr)
        _emit({"error": "protocol_or_execution_error"})
        return 2
