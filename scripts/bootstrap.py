"""Revalidate two upstream fixes offline. These are demonstrations, never agent scores."""

import argparse
import json
import os
from pathlib import Path

from repairloop.evidence import examples
from repairloop.problem import Problem


class Demonstration:
    def __init__(self, number: str, edit: dict):
        self.model = f"maintainer:more-itertools/more-itertools#{number}"
        self.reply = json.dumps(edit, separators=(",", ":"))

    def __call__(self, messages):
        return {"choices": [{"message": {"content": self.reply}}]}


def main():
    os.environ.setdefault("MSWEA_SILENT_STARTUP", "1")
    from repairloop.loop import repair

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("cases", type=Path)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    path = Path(__file__).parent / "fixtures/maintainers.json"
    demos = json.loads(path.read_bytes())
    verified = []
    for number, edit in demos.items():
        task = Problem.load(args.cases / number)
        if task.split != "train" or task.id != f"more-itertools-{number}":
            raise ValueError(f"Not a training case: {number}")
        trace = repair(task, Demonstration(number, edit), policy="default", budget=1)
        if trace["status"] != "accepted":
            raise RuntimeError(f"Unverified demonstration {number}: {trace['status']}")
        verified.append(trace)
        print(task.id, trace["accept_candidate"])
    with os.fdopen(
        os.open(args.out, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600), "w", encoding="utf-8"
    ) as out:
        for row in examples(verified):
            out.write(json.dumps(row) + "\n")


if __name__ == "__main__":
    main()
