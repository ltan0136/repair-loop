"""Probe the retry interface with reference edits. No model runs or model scores."""

import argparse
import json
import tarfile
from pathlib import Path

from quix_training import REVISION, ensure_archive, source
from verified_training import diff_edit

from repairloop.loop import repair
from repairloop.problem import Problem

PRIOR = Path(__file__).resolve().parents[1] / "docs/experiments/quix-eval.json"


def probe(task, audit, fix, policy):
    attempts = iter(["{}", fix])

    def scripted(messages):
        return {"choices": [{"message": {"content": next(attempts)}}]}

    trial = repair(task, scripted, policy=policy, budget=2, audit=audit)
    retry = trial["calls"][1]["messages"]
    return {
        "full_excerpt_in_retry": any(task.excerpt.rstrip() in msg["content"] for msg in retry),
        "second_action": trial["attempts"][1]["status"],
        "decision": trial["status"],
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("fixtures", type=Path)
    parser.add_argument("--archive", type=Path, default=Path(".cache/quixbugs.tgz"))
    args = parser.parse_args()
    ensure_archive(args.archive)
    previous = json.loads(PRIOR.read_bytes())["tasks"]
    result = {}
    with tarfile.open(args.archive) as tar:
        for name, pair in previous.items():
            if len(pair["contextual"]["attempts"]) == 1:
                continue
            task = Problem.load(args.fixtures / "cases" / name)
            if task.fingerprint != pair["case_sha256"]:
                raise ValueError("Changed development case")
            audit = (args.fixtures / "audit" / f"{name}.py").read_text()
            path = f"QuixBugs-{REVISION}/correct_python_programs/{name}.py"
            fixed = source(tar.extractfile(path).read().decode())
            edit = diff_edit(task.files[task.target], fixed)
            if task.apply(edit) != fixed:
                raise ValueError("Reference replacement differs")
            result[name] = {
                policy: probe(task, audit, edit, policy)
                for policy in ("default", "contextual", "grounded")
            }
    print(json.dumps({"kind": "scripted_reference_probe", "tasks": result}, indent=2))


if __name__ == "__main__":
    main()
