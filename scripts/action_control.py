"""Hold each default first reply fixed to isolate edit handling from regeneration."""

import argparse
import hashlib
import json
from pathlib import Path

from repairloop.evidence import compare, read_traces
from repairloop.loop import repair
from repairloop.problem import Problem


def one(task, audit, reply, policy):
    def recorded(messages):
        return {"choices": [{"message": {"content": reply}}]}

    trial = repair(task, recorded, policy=policy, budget=1, audit=audit)
    if trial["status"] not in ("accepted", "rejected", "exhausted"):
        raise ValueError(f"{task.id}: unusable trial")
    return {"status": trial["status"], "attempt": trial["attempts"][0]}


def probe(root, runs):
    traces = read_traces(runs)
    count = compare(traces)["pairs"]
    controls = {t["id"]: t for t in traces if t["policy"] == "default"}
    totals = {p: 0 for p in ("default", "contextual", "grounded")}
    differences = {}
    cases = sorted((root / "cases").glob("*/task.json"))
    if count != len(cases):
        raise ValueError("Incomplete case set")
    for path in cases:
        task = Problem.load(path.parent)
        audit = (root / "audit" / (path.parent.name + ".py")).read_text()
        t = controls[task.id]
        if (
            task.fingerprint != t["case_sha256"]
            or hashlib.sha256(audit.encode()).hexdigest() != t["audit_sha256"]
        ):
            raise ValueError("Changed input snapshot")
        reply = t["calls"][0]["reply"]
        result = {policy: one(task, audit, reply, policy) for policy in totals}
        if result["default"]["attempt"] != t["attempts"][0]:
            raise ValueError("First attempt did not reproduce")
        for policy, item in result.items():
            totals[policy] += int(item["status"] == "accepted")
        if len({item["status"] for item in result.values()}) != 1:
            differences[task.id] = {
                "reply_sha256": hashlib.sha256(reply.encode()).hexdigest(),
                "replay": result,
            }
    return {
        "kind": "fixed_default_first_reply",
        "cases": count,
        "accepted": totals,
        "changes": differences,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("runs", type=Path)
    args = parser.parse_args()
    print(json.dumps(probe(args.root, args.runs), indent=2))


if __name__ == "__main__":
    main()
