"""Check matched inputs and separate the effects of LoRA and retry policy."""

import argparse
import hashlib
import json
from pathlib import Path

from repairloop.evidence import compare, read_traces, usage


def align(base, tuned, records, metrics):
    if (
        any(r["split"] != "train" for r in records)
        or [r["id"] for r in records] != metrics["task_ids"]
        or not metrics["reload_match"]
    ):
        raise ValueError("Training data and adapter metadata do not match")
    seen = {r[k] for r in records for k in ("id", "base", "case_sha256")}
    nodes = {}
    for label, series in (("base", base), ("tuned", tuned)):
        compare(series)
        if len({(t["model"], t["seed"], t["budget"], t["max_tokens"]) for t in series}) != 1:
            raise ValueError("Mixed inference settings")
        for t in series:
            if (
                t["split"] != "test"
                or t["policy"] not in ("default", "grounded")
                or any(t[k] in seen for k in ("id", "base", "case_sha256"))
            ):
                raise ValueError("Unexpected policy, partition or overlapping training input")
            cell = nodes.setdefault(t["id"], {})
            if cell:
                anchor = next(iter(cell.values()))
                fields = ("case_sha256", "audit_sha256", "seed", "budget", "max_tokens")
                if (
                    any(anchor[k] != t[k] for k in fields)
                    or anchor["calls"][0]["messages"] != t["calls"][0]["messages"]
                ):
                    raise ValueError(f"{t['id']}: unmatched prompts or budget")
            cell[f"{label}_{t['policy']}"] = t
    if not nodes or any(len(cell) != 4 for cell in nodes.values()):
        raise ValueError("Incomplete adapter comparison")
    if base[0]["model"] == tuned[0]["model"]:
        raise ValueError("Use distinct pinned model labels")
    return nodes


def summarize(nodes):
    results = {}
    for name in ("base_default", "base_grounded", "tuned_default", "tuned_grounded"):
        rows = [cell[name] for cell in nodes.values()]
        accepted = [row for row in rows if row["status"] == "accepted"]
        results[name] = {
            "calls": sum(len(row["calls"]) for row in rows),
            "input_tokens": usage(rows, "input_tokens"),
            "output_tokens": usage(rows, "output_tokens"),
            "executed_tasks": sum(any("count" in a for a in row["attempts"]) for row in rows),
            "ending_in_rejection": sum(row["status"] == "rejected" for row in rows),
            "accepted": [row["id"] for row in accepted],
            "accepted_on_retry": [row["id"] for row in accepted if len(row["calls"]) > 1],
        }
    return results


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for field in ("base", "tuned", "records", "metrics"):
        parser.add_argument(field, type=Path)
    args = parser.parse_args()
    data = args.records.read_bytes()
    metrics = json.loads(args.metrics.read_bytes())
    records = [json.loads(line) for line in data.splitlines()]
    nodes = align(read_traces(args.base), read_traces(args.tuned), records, metrics)
    print(
        json.dumps(
            {
                "training_sha256": hashlib.sha256(data).hexdigest(),
                "train": len(records),
                "test": len(nodes),
                "cells": summarize(nodes),
            },
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
