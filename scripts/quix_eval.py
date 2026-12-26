"""Build six disjoint transfer probes for the frozen agent policy."""

import argparse
import json
import tarfile
from pathlib import Path

from quix_training import REVISION, TASKS, checks, ensure_archive, source

from repairloop.sandbox import run_check

# Each public input is new. Reserve the complete upstream suite for acceptance.
PROBES = {
    "gcd": (
        "Compute the greatest common divisor of nonnegative integers without infinite recursion.",
        ([48, 18], 6),
        [([35, 10], 5), ([0, 29], 29)],
    ),
    "is_valid_parenthesization": (
        "Accept exactly balanced parentheses, including nested pairs and the empty string.",
        (["(()"], False),
        [(["()("], False), ([""], True)],
    ),
    "next_palindrome": (
        "Given a palindromic decimal digit list, return the next larger palindrome as digits.",
        ([[9, 9]], [1, 0, 1]),
        [([[9]], [1, 1]), ([[2, 9, 2]], [3, 0, 3])],
    ),
    "powerset": (
        "Return every subset in the expected order, including the empty subset.",
        ([[1, 2]], [[], [2], [1], [1, 2]]),
        [([[7]], [[], [7]]), ([[2, 3]], [[], [3], [2], [2, 3]])],
    ),
    "rpn_eval": (
        "Evaluate reverse Polish expressions with floats and the four arithmetic operators.",
        ([[10.0, 2.0, "-"]], 8.0),
        [([[12.0, 4.0, "/"]], 3.0), ([[1.0, 2.0, "-"]], -1.0)],
    ),
    "shunting_yard": (
        "Convert infix tokens to postfix in left-associative order respecting operator precedence.",
        ([[1, "+", 2]], [1, 2, "+"]),
        [([[5, "*", 3, "+", 1]], [5, 3, "*", 1, "+"]), ([[7]], [7])],
    ),
}


def prepare(tar, root, name, issue, probe, audit):
    def read(relative):
        return tar.extractfile(f"QuixBugs-{REVISION}/{relative}").read().decode()

    before = source(read(f"python_programs/{name}.py"))
    after = source(read(f"correct_python_programs/{name}.py"))
    upstream = [
        json.loads(line)
        for line in read(f"json_testcases/{name}.json").splitlines()
        if line.strip()
    ]
    if any(row[0] in (probe[0], *(item[0] for item in audit)) for row in upstream):
        raise ValueError(f"Duplicate test input for {name}")
    base = root / "cases" / name
    suites = {
        base / "public.py": checks(name, [probe]),
        base / "accept.py": checks(name, upstream),
        root / "audit" / f"{name}.py": checks(name, audit),
    }
    for suite in suites.values():
        original = run_check({"solution.py": before}, suite)
        reference = run_check({"solution.py": after}, suite)
        if (
            original.status != "fail"
            or reference.status != "pass"
            or original.tests != reference.tests
        ):
            raise ValueError(f"Unscorable case {name}: {original.status}/{reference.status}")
    # Only the pre-fix source is copied. Correct programs never enter the task.
    (base / "src").mkdir(parents=True)
    (base / "src/solution.py").write_text(before, encoding="utf-8")
    task = {
        "id": f"quixbugs-{name}",
        "issue": issue,
        "base": REVISION,
        "target": "solution.py",
        "start": 1,
        "end": before.count("\n"),
        "split": "test",
    }
    (base / "task.json").write_text(json.dumps(task, indent=2) + "\n", encoding="utf-8")
    for path, suite in suites.items():
        path.write_text(suite, encoding="utf-8")
    print(name, len(upstream), "upstream tests")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive", type=Path, default=Path(".cache/quixbugs.tgz"))
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    if TASKS.keys() & PROBES.keys():
        raise ValueError("Overlapping evaluation and training tasks")
    ensure_archive(args.archive)
    args.out.mkdir(exist_ok=False, parents=True, mode=0o700)
    (args.out / "audit").mkdir()
    with tarfile.open(args.archive) as tar:
        for name, (issue, probe, audit) in PROBES.items():
            prepare(tar, args.out, name, issue, probe, audit)


if __name__ == "__main__":
    main()
