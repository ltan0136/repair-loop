"""Pair only comparable trials. Export one approved target per training task."""

import json
from collections import defaultdict
from pathlib import Path

POLICIES = ("default", "recover", "adaptive", "contextual", "grounded")


def read_traces(root: Path) -> list[dict]:
    paths = sorted(root.rglob("trace.json"))
    if not paths:
        raise ValueError(f"No traces under {root}")
    traces = []
    for path in paths:
        t = json.loads(path.read_bytes())
        if t["schema"] != 1 or t["policy"] not in POLICIES:
            raise ValueError(f"Unknown trace format at {path}")
        traces.append(t)
    return traces


def usage(traces, key):
    values = [call[key] for t in traces for call in t["calls"]]
    return sum(values) if all(type(n) is int and n >= 0 for n in values) else None


def compare(traces: list[dict]) -> dict:
    if not traces:
        raise ValueError("No trials")
    challengers = {t["policy"] for t in traces} - {"default"}
    if len(challengers) != 1 or not challengers <= set(POLICIES):
        raise ValueError("Compare one challenger against default at a time")
    challenger = challengers.pop()
    pair_keys = ("default", challenger)
    groups = defaultdict(dict)
    for t in traces:
        if t["status"] not in ("accepted", "rejected", "exhausted"):
            raise ValueError(f"{t['id']}: unusable trial ({t['status']})")
        group = groups[t["id"]]
        if t["policy"] in group:
            raise ValueError(f"Duplicate trial for {t['id']}")
        group[t["policy"]] = t
    wins, losses = [], []
    for name, pair in groups.items():
        if set(pair) != set(pair_keys):
            raise ValueError(f"Missing trial for {name}")
        a, b = pair["default"], pair[challenger]
        for key in ("case_sha256", "model", "seed", "budget", "split"):
            if a[key] != b[key]:
                raise ValueError(f"{name}: mismatched {key}")
        if a.get("max_tokens", 480) != b.get("max_tokens", 480):
            raise ValueError(f"{name}: mismatched output budget")
        if a.get("audit_sha256") != b.get("audit_sha256"):
            raise ValueError(f"{name}: mismatched audit suites")
        if (
            not a["calls"]
            or not b["calls"]
            or a["calls"][0]["messages"] != b["calls"][0]["messages"]
        ):
            raise ValueError(f"{name}: missing or unequal first prompts")
        if a["status"] != "accepted" and b["status"] == "accepted":
            wins.append(name)
        elif a["status"] == "accepted" and b["status"] != "accepted":
            losses.append(name)
    report = {"pairs": len(groups), f"{challenger}_only": wins, "default_only": losses}
    for policy in pair_keys:
        runs = [pair[policy] for pair in groups.values()]
        report[policy] = {
            "accepted": sum(t["status"] == "accepted" for t in runs),
            "calls": sum(len(t["calls"]) for t in runs),
            "public_candidates_executed": sum("count" in a for t in runs for a in t["attempts"]),
            "input_tokens": usage(runs, "input_tokens"),
            "output_tokens": usage(runs, "output_tokens"),
            "elapsed_seconds": round(sum(t["seconds"] for t in runs), 3),
        }
    return report


def examples(traces: list[dict]) -> list[dict]:
    """The target is only the final edit. Earlier failed replies are context, never labels."""
    selected = {}
    for t in traces:
        if t["split"] != "train" or t["status"] != "accepted" or t["model"] == "replay":
            continue
        if (
            t["public_base"]["status"] != "fail"
            or t["accept_base"]["status"] != "fail"
            or t["accept_candidate"]["status"] != "pass"
            or t["attempts"][-1]["status"] != "pass"
            or not t["public_base"]["count"]
            or t["public_base"]["count"] != t["attempts"][-1]["count"]
            or not t["accept_base"]["count"]
            or t["accept_base"]["count"] != t["accept_candidate"]["count"]
            or len(t["calls"]) != len(t["attempts"])
        ):
            raise ValueError(f"Inconsistent acceptance record for {t['id']}")
        if "audit_sha256" in t and (
            t.get("audit_base", {}).get("status") != "fail"
            or t.get("audit_candidate", {}).get("status") != "pass"
            or not t["audit_base"]["count"]
            or t["audit_base"]["count"] != t["audit_candidate"]["count"]
        ):
            raise ValueError(f"Incomplete additional audit for {t['id']}")
        name = t["id"]
        if name in selected:
            previous = selected[name]
            if previous["case_sha256"] != t["case_sha256"]:
                raise ValueError(f"Conflicting training cases for {name}")
            if len(previous["calls"]) <= len(t["calls"]):
                continue
        selected[name] = t

    records = []
    for name, trace in selected.items():
        call = trace["calls"][-1]
        records.append(
            {
                "id": name,
                "split": "train",
                "case_sha256": trace["case_sha256"],
                "base": trace["base"],
                "teacher": trace["model"],
                "policy": trace["policy"],
                "prompt": call["messages"],
                "completion": [{"role": "assistant", "content": call["reply"]}],
            }
        )
    return records
