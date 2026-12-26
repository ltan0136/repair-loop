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
    parser.add_argument("--budget", type=int, choices=range(1, 11), default=3)
    args = parser.parse_args()
    cases = sorted(p.parent for p in args.cases.glob("*/task.json"))
    if not cases:
        parser.error("No cases found")
    args.out.mkdir(parents=True, exist_ok=False, mode=0o700)
    for index, task in enumerate(cases):
        order = ("recover", "default") if index % 2 else ("default", "recover")
        for policy in order:
            out = args.out / task.name / policy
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
                ],
                check=False,
            )
            if result.returncode not in (0, 1) or not (out / "trace.json").is_file():
                sys.exit(f"Incomplete run for {task.name} {policy}")
    print(json.dumps(compare(read_traces(args.out)), indent=2))


if __name__ == "__main__":
    main()
