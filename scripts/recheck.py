"""Replay the published accepted edits without a model and verify their source hashes."""

import argparse
import json
import os
from pathlib import Path

from repairloop.problem import Problem


def main():
    os.environ.setdefault("MSWEA_SILENT_STARTUP", "1")
    from repairloop.loop import repair

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("cases", type=Path)
    args = parser.parse_args()
    path = Path(__file__).parents[1] / "docs/pilot.json"
    data = json.loads(path.read_bytes())
    verified = 0
    for number, pair in data["tasks"].items():
        task = Problem.load(args.cases / number)
        if task.fingerprint != pair["case_sha256"]:
            raise ValueError(f"Case changed: {number}")
        for policy in ("default", "recover"):
            trial = pair[policy]
            if trial["status"] != "accepted":
                continue
            edit = data["edits"][trial["candidate_sha256"]]

            def replay(messages, edit=edit):
                return {"choices": [{"message": {"content": json.dumps(edit)}}]}

            record = repair(task, replay, policy=policy, budget=1)
            if (
                record["status"] != "accepted"
                or record["attempts"][0]["sha256"] != trial["candidate_sha256"]
                or record["accept_candidate"]["count"] != trial["accept_tests"]
            ):
                raise RuntimeError(f"Replay failed: {number} {policy}")
            verified += 1
            print(task.id, policy, record["accept_candidate"])
    if not verified:
        raise RuntimeError("The report contained no accepted patches")


if __name__ == "__main__":
    main()
