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

    case = Problem.load(args.case)
    if args.case.resolve() in args.out.resolve().parents:
        raise ValueError("Choose an output folder outside the case")
    args.out.mkdir(parents=True, exist_ok=False, mode=0o700)
    chat = LocalChat(args.model, args.port, args.seed)
    audit = args.audit.read_text(encoding="utf-8") if args.audit else None
    trace = repair(case, chat, policy=args.policy, budget=args.budget, audit=audit)
    patch = trace.pop("patch", None)
    (args.out / "trace.json").write_text(json.dumps(trace, indent=2) + "\n", encoding="utf-8")
    if patch is not None:
        (args.out / "accepted.patch").write_text(patch, encoding="utf-8")
    print(
        f"{case.id} {args.policy} {trace['status']} ({len(trace['calls'])} calls, {trace['seconds']}s)"
    )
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
    live.add_argument("case", type=Path)
    live.add_argument("--out", type=Path, required=True)
    live.add_argument(
        "--policy", choices=["default", "recover", "adaptive", "contextual"], default="recover"
    )
    live.add_argument("--budget", type=int, choices=range(1, 11), default=3)
    live.add_argument(
        "--audit", type=Path, help="Additional independent Checks suite required for acceptance"
    )
    live.add_argument("--model", required=True)
    live.add_argument("--port", type=int, default=8080)
    live.add_argument("--seed", type=int, default=421)
    live.set_defaults(handler=run)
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
