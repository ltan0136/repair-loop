"""Recheck saved accepted changes from a paired run against additional audits."""

import argparse
import hashlib
import json
import os
from pathlib import Path

from repairloop.evidence import POLICIES, compare, read_traces, usage
from repairloop.problem import Problem
from repairloop.sandbox import run_check


def reconstruct(task, policy, record):
    from repairloop.adaptive import apply_edit

    reply = json.dumps(record["edit"])
    if policy in ("adaptive", "contextual", "grounded"):
        edited, operation = apply_edit(task, reply, allow_entry=record["operation"] == "entry")
        if operation != record["operation"]:
            raise ValueError("Edit operation mismatch")
    else:
        edited = task.apply(reply)
    digest = hashlib.sha256(edited.encode()).hexdigest()
    if digest != record["candidate_sha256"]:
        raise ValueError("Reconstructed candidate differs from the one tested")
    return edited


def recheck(task, policy, record, audit):
    edited = reconstruct(task, policy, record)
    files = {**task.files, task.target: edited}
    for index, checks in enumerate((task.public, task.accept, audit)):
        before, after = run_check(task.files, checks), run_check(files, checks)
        if before.status != "fail" or before.tests != after.tests:
            raise ValueError(f"{task.id}: invalid verification suite")
        if after.status != "pass":
            if index != 2 or after.status != "fail":
                raise ValueError(f"{task.id}: could not reproduce an existing result")
            return "rejected"
    return "passed"


def report(cases, root, audit_dir, include_edits=False):
    traces = read_traces(root)
    totals = compare(traces)
    tasks = {p.parent.name: Problem.load(p.parent) for p in cases.glob("*/task.json")}
    if len(tasks) != totals["pairs"]:
        raise ValueError("Each supplied case must have one pair")
    models = {(t["model"], t["seed"], t["budget"], t.get("max_tokens", 480)) for t in traces}
    if len(models) != 1:
        raise ValueError("One model, seed and budget required")
    model, seed, budget, max_tokens = models.pop()
    result = {
        "model": model,
        "seed": seed,
        "budget": budget,
        "max_tokens": max_tokens,
        "totals": totals,
        "tasks": {},
    }
    for name, task in sorted(tasks.items()):
        audit = (audit_dir / f"{name}.py").read_text(encoding="utf-8")
        audit_hash = hashlib.sha256(audit.encode()).hexdigest()
        pair = [t for t in traces if t["id"] == task.id]
        if len(pair) != 2 or any(t["case_sha256"] != task.fingerprint for t in pair):
            raise ValueError(f"{name}: wrong input snapshot")
        item = {
            "case_sha256": task.fingerprint,
            "audit_sha256": audit_hash,
            "same_first_reply": pair[0]["calls"][0]["reply"] == pair[1]["calls"][0]["reply"],
        }
        for trace in pair:
            if trace.get("audit_sha256", audit_hash) != audit_hash:
                raise ValueError("Audit changed")
            policy = trace["policy"]
            entry = {
                "status": trace["status"],
                "attempts": [a["status"] for a in trace["attempts"]],
                "input_tokens": usage([trace], "input_tokens"),
                "output_tokens": usage([trace], "output_tokens"),
            }
            if include_edits:
                for stage in ("accept_candidate", "audit_candidate"):
                    if stage in trace:
                        entry[stage] = trace[stage]
            totals[policy].setdefault("audited", 0)
            if trace["status"] == "accepted":
                entry["edit"] = json.loads(trace["calls"][-1]["reply"])
                entry["operation"] = trace["attempts"][-1].get("operation", "literal")
                entry["candidate_sha256"] = trace["attempts"][-1]["sha256"]
                entry["audit"] = recheck(task, policy, entry, audit)
                if not include_edits or entry["audit"] != "passed":
                    del entry["edit"]
                totals[policy]["audited"] += int(entry["audit"] == "passed")
            item[policy] = entry
        result["tasks"][name] = item
    return result


def replay(cases, snapshot, audit_dir):
    data = json.loads(snapshot.read_bytes())
    folders = {p.parent.name: p.parent for p in cases.glob("*/task.json")}
    if not folders or set(folders) != set(data["tasks"]):
        raise ValueError("Case set changed")
    counts = {p: 0 for p in POLICIES if p in data["totals"]}
    for name, folder in sorted(folders.items()):
        task = Problem.load(folder)
        pair = data["tasks"][name]
        audit = (audit_dir / f"{name}.py").read_text(encoding="utf-8")
        if (
            task.fingerprint != pair["case_sha256"]
            or hashlib.sha256(audit.encode()).hexdigest() != pair["audit_sha256"]
        ):
            raise ValueError(f"{name}: input or audit changed")
        for policy in counts:
            entry = pair[policy]
            if entry.get("audit") == "passed":
                if (
                    entry["status"] != "accepted"
                    or "edit" not in entry
                    or recheck(task, policy, entry, audit) != "passed"
                ):
                    raise ValueError(f"{name}: could not verify {policy} edit")
                counts[policy] += 1
    if not counts or any(counts[p] != data["totals"][p]["audited"] for p in counts):
        raise ValueError("Reported counts do not match")
    return counts


def main():
    os.environ.setdefault("MSWEA_SILENT_STARTUP", "1")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("cases", type=Path)
    parser.add_argument("runs", type=Path, nargs="?")
    parser.add_argument(
        "--include-edits", action="store_true", help="Include audited edits in output"
    )
    parser.add_argument(
        "--replay", type=Path, help="Revalidate a published report with audited edits"
    )
    parser.add_argument("--audit-dir", type=Path, default=Path(__file__).parent / "audit")
    args = parser.parse_args()
    if bool(args.runs) == bool(args.replay):
        parser.error("Provide either a runs folder or --replay with a report")
    if args.replay:
        result = replay(args.cases, args.replay, args.audit_dir)
    else:
        result = report(args.cases, args.runs, args.audit_dir, args.include_edits)
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
