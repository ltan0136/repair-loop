"""Make a separate, paired diagnostic set with same-module helper contracts."""

import argparse
import json
from pathlib import Path

from repairloop.helpers import single_helper
from repairloop.problem import Problem


def prepare(cases: Path, out: Path):
    out.mkdir(parents=True, exist_ok=False, mode=0o700)
    for path in sorted(cases.glob("*/task.json")):
        task = Problem.load(path.parent)
        helper = single_helper(task)
        if not helper:
            continue
        target = out / path.parent.name
        target.mkdir()
        meta = json.loads(path.read_bytes())
        meta["issue"] += (
            f"\nLocal helper contracts:\n{helper.contract}\n"
            "Review the defaults of these helpers. If their behavior explains the bug, "
            "prefer correcting the existing call site."
        )
        for name, contents in task.files.items():
            src = target / "src" / name
            src.parent.mkdir(parents=True, exist_ok=True)
            src.write_bytes(contents.encode())
        (target / "task.json").write_text(json.dumps(meta, indent=2) + "\n", encoding="utf-8")
        (target / "public.py").write_bytes(task.public.encode())
        (target / "accept.py").write_bytes(task.accept.encode())
        print(task.id)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("cases", type=Path)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    prepare(args.cases, args.out)
