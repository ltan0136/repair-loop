"""Run the same cases under both policies, alternating which policy goes first."""

import argparse
import json
import subprocess
import sys
from pathlib import Path

from repairloop.evidence import compare, read_traces


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("cases", type=Path)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--model", required=True)
    parser.add_argument("--port", type=int, default=8080)
    parser.add_argument("--max-tokens", type=int, default=480)
    parser.add_argument("--timeout", type=int, default=120)
    parser.add_argument("--budget", type=int, choices=range(1, 11), default=3)
    parser.add_argument(
        "--challenger", choices=("recover", "adaptive", "contextual", "grounded"), default="recover"
    )
    parser.add_argument(
        "--audit-dir", type=Path, help="Directory with <case directory>.py audit files"
    )
    args = parser.parse_args()
    cases = sorted(p.parent for p in args.cases.glob("*/task.json"))
    if not cases:
        parser.error("No cases found")
    args.out.mkdir(parents=True, exist_ok=False, mode=0o700)
    for index, task in enumerate(cases):
        order = (args.challenger, "default") if index % 2 else ("default", args.challenger)
        for policy in order:
            out = args.out / task.name / policy
            audit = ["--audit", str(args.audit_dir / f"{task.name}.py")] if args.audit_dir else []
            result = subprocess.run(
                [
                    sys.executable,
                    "-m",
                    "repairloop.cli",
                    "run",
                    str(task),
                    "--policy",
                    policy,
                    "--out",
                    str(out),
                    "--model",
                    args.model,
                    "--port",
                    str(args.port),
                    "--budget",
                    str(args.budget),
                    "--max-tokens",
                    str(args.max_tokens),
                    "--timeout",
                    str(args.timeout),
                    *audit,
                ],
                check=False,
            )
            if result.returncode not in (0, 1) or not (out / "trace.json").is_file():
                sys.exit(f"Incomplete run for {task.name} {policy}")
    print(json.dumps(compare(read_traces(args.out)), indent=2))


if __name__ == "__main__":
    main()
