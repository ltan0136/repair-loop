"""Command-line entry point."""

import argparse
import json
import os
import sys
from pathlib import Path

from .client import LocalChat
from .evidence import compare, examples, read_traces
from .problem import Problem


def run(args):
    os.environ.setdefault("MSWEA_SILENT_STARTUP", "1")
    from .loop import repair

    if args.staged:
        from .job import Job, run_job

        case = Job.load(args.case)
    else:
        case = Problem.load(args.case)
    if args.case.resolve() in args.out.resolve().parents:
        raise ValueError("Choose an output folder outside the case")
    chat = LocalChat(args.model, args.port, args.seed, args.max_tokens, args.timeout)
    args.out.mkdir(parents=True, exist_ok=False, mode=0o700)
    if args.staged:
        trace = run_job(case, chat, policy=args.policy, budget=args.budget, ruff=args.ruff)
        calls = sum(len(stage["calls"]) for stage in trace["stages"])
    else:
        audit = args.audit.read_text(encoding="utf-8") if args.audit else None
        trace = repair(case, chat, policy=args.policy, budget=args.budget, audit=audit)
        calls = len(trace["calls"])
    patch = trace.pop("patch", None)
    log_name = "job-result.json" if args.staged else "trace.json"

    def emit(name, text):
        staging = args.out / f".{name}.tmp"
        staging.write_text(text, encoding="utf-8")
        staging.replace(args.out / name)

    emit(log_name, json.dumps(trace, indent=2) + "\n")
    if patch is not None:
        emit("accepted.patch", patch)
    elapsed = "" if args.staged else f", {trace['seconds']}s"
    print(f"{case.id} {args.policy} {trace['status']} ({calls} calls{elapsed})")
    if trace.get("diagnostic"):
        print(trace["diagnostic"], file=sys.stderr)
    if trace["status"] in (
        "inference_error",
        "public_unavailable",
        "acceptance_invalid",
        "invalid_public_suite",
    ):
        return 2
    return 0 if patch is not None else 1


def release_bundle(args):
    os.environ.setdefault("MSWEA_SILENT_STARTUP", "1")
    from .release import release

    return release(args)


def report(args):
    print(json.dumps(compare(read_traces(args.root)), indent=2))
    return 0


def export(args):
    rows = examples(read_traces(args.root))
    if not rows:
        raise ValueError("No independently accepted training examples")
    with os.fdopen(
        os.open(args.out, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600), "w", encoding="utf-8"
    ) as fp:
        for row in rows:
            fp.write(json.dumps(row) + "\n")
    print(f"Wrote {len(rows)} examples to {args.out}")
    return 0


def main(argv=None):
    parser = argparse.ArgumentParser(prog="repair-loop")
    commands = parser.add_subparsers(required=True)
    live = commands.add_parser("run", help="Repair a case using a local JSON-schema chat server")
    live.set_defaults(staged=False)
    staged = commands.add_parser(
        "job", help="Localize public failures and verify a multi-stage file repair"
    )
    staged.set_defaults(handler=run, staged=True)
    staged.add_argument(
        "--ruff",
        type=Path,
        help="Trusted Ruff executable for isolated formatting before final checks",
    )
    for command in (live, staged):
        command.add_argument("case", type=Path)
        command.add_argument("--out", type=Path, required=True)
        command.add_argument(
            "--policy",
            choices=["default", "recover", "adaptive", "contextual", "grounded"],
            default="grounded" if command is staged else "recover",
        )
        command.add_argument("--budget", type=int, choices=range(1, 11), default=3)
        command.add_argument("--model", required=True)
        command.add_argument("--port", type=int, default=8080)
        command.add_argument("--max-tokens", type=int, default=480)
        command.add_argument(
            "--timeout", type=int, default=120, help="Chat HTTP timeout in seconds"
        )
        command.add_argument("--seed", type=int, default=421)
    live.add_argument(
        "--audit", type=Path, help="Additional independent Checks suite required for acceptance"
    )
    live.set_defaults(handler=run)
    bundle = commands.add_parser(
        "release", help="Recheck independent fixes as one reviewable patch"
    )
    bundle.add_argument("bundle", type=Path)
    bundle.add_argument("--submissions", type=Path, required=True)
    bundle.add_argument("--out", type=Path, required=True)
    bundle.set_defaults(handler=release_bundle)
    paired = commands.add_parser("compare", help="Summarize a matched default and challenger run")
    paired.add_argument("root", type=Path)
    paired.set_defaults(handler=report)
    dataset = commands.add_parser("export", help="Export accepted training records as JSONL")
    dataset.add_argument("root", type=Path)
    dataset.add_argument("--out", type=Path, required=True)
    dataset.set_defaults(handler=export)
    args = parser.parse_args(argv)
    try:
        return args.handler(args)
    except (OSError, ValueError, RuntimeError, KeyError, TypeError, IndexError) as exc:
        print(f"repair-loop: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
