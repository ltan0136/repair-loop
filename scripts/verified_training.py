"""Build sandbox-verified edit targets from a pinned HumanEvalPack Python snapshot."""

import argparse
import ast
import concurrent.futures
import hashlib
import json
import os
import re
import urllib.request
from collections import Counter
from pathlib import Path

from repairloop.evidence import examples
from repairloop.problem import Problem
from repairloop.sandbox import run_check

REVISION = "9a41762f73a8cb23bb5811b73d5aab164efcf378"
SHA256 = "ed5f15d789156e21222bfcd556c425a39042355c84ae1e8b058abd6a3d7f8075"
URL = f"https://huggingface.co/datasets/bigcode/humanevalpack/resolve/{REVISION}/python/test-00000-of-00001.parquet"


def diff_edit(before, after):
    """Use the shortest differing line block, growing adjacent context when needed."""
    a, b = before.splitlines(), after.splitlines()
    prefix = 0
    while prefix < min(len(a), len(b)) and a[prefix] == b[prefix]:
        prefix += 1
    if a == b:
        raise ValueError("Identical programs")
    suffix = 0
    while suffix < min(len(a), len(b)) - prefix and a[-suffix - 1] == b[-suffix - 1]:
        suffix += 1
    for context in range(prefix + suffix + 1):
        for left in range(min(context, prefix) + 1):
            right = context - left
            if right > suffix:
                continue
            old = "\n".join(a[prefix - left : len(a) - suffix + right])
            new = "\n".join(b[prefix - left : len(b) - suffix + right])
            indent = old[: len(old) - len(old.lstrip())]
            if indent and new.startswith(indent):
                old, new = old[len(indent) :], new[len(indent) :]
            if old and before.count(old) == 1 and before.replace(old, new) == after:
                return json.dumps({"old": old, "new": new}, separators=(",", ":"))
    raise ValueError("No exact replacement")


def tests_for(row):
    """Keep self-contained assertions only, with distinct literal input tuples."""
    selected = {}
    name = row["entry_point"]
    for text in (row["example_test"], row["test"]):
        for node in ast.walk(ast.parse(text)):
            if not isinstance(node, ast.Assert):
                continue
            direct = [
                call
                for call in ast.walk(node.test)
                if isinstance(call, ast.Call)
                and isinstance(call.func, ast.Name)
                and call.func.id == name
            ]
            if len(direct) != 1 or direct[0].keywords:
                continue
            call = direct[0]
            try:
                values = tuple(ast.literal_eval(a) for a in call.args)
            except (ValueError, TypeError):
                continue
            if any(
                isinstance(n, ast.Name)
                and n.id not in {name, "abs", "len", "sorted", "set", "round", "list"}
                for n in ast.walk(node.test)
            ):
                continue
            test = "assert " + ast.unparse(node.test)
            if len(test) <= 280:
                selected.setdefault(repr(values), test)
    return list(selected.values())


def suite(name, assertions):
    code = f"import unittest\nfrom solution import {name}\n\nclass Checks(unittest.TestCase):\n"
    for i, assertion in enumerate(assertions):
        code += f"    def test_{i}(self):\n        {assertion}\n"
    return code


def failing_indices(files, name, assertions):
    """The single discovery process exposes only integer indices. Verify again in clean runs."""
    lines = ["bad = []"]
    for i, assertion in enumerate(assertions):
        lines.extend(["try:", "    " + assertion, "except Exception:", f"    bad.append({i})"])
    lines.append("self.fail('indices=' + repr(bad))")
    result = run_check(files, suite(name, ["\n        ".join(lines)]), timeout=3)
    match = re.search(r"AssertionError: indices=(\[[\d, ]*\])", result.detail)
    if result.status != "fail" or not match:
        return []
    return json.loads(match[1])


def verify(row):
    from repairloop.loop import repair

    name = row["entry_point"]
    if row["failure_symptoms"] != "incorrect output" or name in {
        "string_to_md5",
        "do_algebra",
        "encrypt",
        "decode_shift",
        "decode_cyclic",
        "modp",
        "greatest_common_divisor",
        "match_parens",
        "correct_bracketing",
        "make_palindrome",
    }:
        return "scope"
    try:
        sources = [
            ast.unparse(ast.parse(row["declaration"] + row[key])) + "\n"
            for key in ("buggy_solution", "canonical_solution")
        ]
        before, after = sources
        tests = tests_for(row)
        edit = diff_edit(before, after)
    except (SyntaxError, ValueError):
        return "unsupported"
    if len(tests) < 2 or len(before) > 1800 or len(edit) > 370:
        return "size_or_tests"
    files = {"solution.py": before}
    failed = failing_indices(files, name, tests)
    if len(failed) < 2:
        return "too_few_red_inputs"
    public = tests.pop(failed[0])
    issue = row["instruction"].split("\n", 1)[-1].split(">>>")[0].strip()[:340]
    task = Problem(
        "hep-" + row["task_id"].split("/")[-1],
        REVISION,
        "train",
        issue,
        "solution.py",
        1,
        before.count("\n"),
        files,
        suite(name, [public]),
        suite(name, tests),
    )
    if task.apply(edit) != after:
        raise ValueError("Mismatched correction")

    def teacher(messages):
        return {"choices": [{"message": {"content": edit}}]}

    teacher.model = f"reference:bigcode/humanevalpack@{REVISION}"
    trace = repair(
        task, teacher, policy="default", budget=1, run=lambda f, s: run_check(f, s, timeout=4)
    )
    if trace["status"] != "accepted":
        return "verification_failed"
    record = examples([trace])[0]
    record.update(bug_type=row["bug_type"], verification_tests=len(tests))
    return record


def main():
    import pyarrow.parquet as pq

    from repairloop import loop  # noqa: F401

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive", type=Path, default=Path(".cache/hep-python.parquet"))
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--workers", type=int, default=3, choices=range(1, 5))
    args = parser.parse_args()
    if not args.archive.exists():
        args.archive.parent.mkdir(parents=True, exist_ok=True)
        with urllib.request.urlopen(URL, timeout=90) as response:
            blob = response.read(1 << 20)
        if hashlib.sha256(blob).hexdigest() != SHA256:
            raise ValueError("Unexpected dataset hash")
        args.archive.write_bytes(blob)
    if hashlib.sha256(args.archive.read_bytes()).hexdigest() != SHA256:
        raise ValueError("Dataset hash mismatch")
    raw = pq.read_table(args.archive).to_pylist()
    with concurrent.futures.ThreadPoolExecutor(args.workers) as pool:
        results = list(pool.map(verify, raw))
    records = [r for r in results if isinstance(r, dict)]
    if not records or len({r["id"] for r in records}) != len(records):
        raise ValueError("Require distinct verified training records")
    with os.fdopen(os.open(args.out, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600), "w") as out:
        for record in records:
            out.write(json.dumps(record) + "\n")
    print(
        json.dumps(
            {
                "raw": len(raw),
                "verified": len(records),
                "categories": Counter(r["bug_type"] for r in records),
                "excluded": Counter(r for r in results if isinstance(r, str)),
                "held_checks": sum(r["verification_tests"] for r in records),
            },
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
