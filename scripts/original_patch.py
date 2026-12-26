"""Recheck an accepted historical trace and export a review patch on the actual upstream path."""

import argparse
import hashlib
import json
from pathlib import Path

from historical import CASES, MANIFEST, checks, problem
from review_pairs import recheck, reconstruct

from repairloop.evidence import POLICIES
from repairloop.projection import original_patch


def export(trace, cache):
    pins = json.loads(MANIFEST.read_bytes())
    name = trace["id"].removeprefix("bugsinpy-")
    policy = trace["policy"]
    if name not in pins or trace["status"] != "accepted" or policy not in POLICIES:
        raise ValueError("Expected an accepted historical run")
    pin = pins[name]
    task = problem(cache, name, pin)
    audit = checks(name, CASES[name].audit)
    if (
        task.id != trace["id"]
        or task.base != trace["base"]
        or task.fingerprint != trace["case_sha256"]
        or hashlib.sha256(audit.encode()).hexdigest() != trace.get("audit_sha256")
    ):
        raise ValueError("Input or audit mismatch")
    record = {
        "edit": json.loads(trace["calls"][-1]["reply"]),
        "operation": trace["attempts"][-1].get("operation", "literal"),
        "candidate_sha256": trace["attempts"][-1]["sha256"],
    }
    if recheck(task, policy, record, audit) != "passed":
        raise ValueError("Independent recheck failed")
    return original_patch(
        task,
        reconstruct(task, policy, record),
        (cache / f"{name}.buggy").read_bytes(),
        path=pin["file"],
        digest=pin["buggy_sha256"],
        lines=tuple(pin["buggy_lines"]),
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("trace", type=Path)
    parser.add_argument("--cache", type=Path, default=Path(".cache/historical"))
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    args.cache.mkdir(exist_ok=True, parents=True)
    result = export(json.loads(args.trace.read_bytes()), args.cache)
    with args.out.open("x", encoding="utf-8") as out:
        out.write(result)


if __name__ == "__main__":
    main()
