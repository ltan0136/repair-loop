"""Verify distinct QuixBugs demonstrations and export only validated training rows."""

import argparse
import ast
import hashlib
import json
import os
import re
import tarfile
import urllib.request
from pathlib import Path

from repairloop.evidence import examples
from repairloop.problem import Problem
from repairloop.sandbox import run_check

REVISION = "4257f44b0ff1181dedaedee6a447e133219fcebf"
SHA256 = "b9f87db002c152e579f9fab860417b122ad9d7e6240f311dbf49082965151b1f"
REPO = "jkoppel/QuixBugs"
TASKS = {
    "bucketsort": "Sort a list of integers using the bucket counts.",
    "find_in_sorted": "Binary search must terminate even in a one-element interval.",
    "flatten": "Flatten nested lists and yield their leaf values.",
    "get_factors": "Return a list of the prime factors of a positive integer.",
    "hanoi": "Move all disks from the start peg to the requested destination.",
    "kheapsort": "Sort a nearly ordered list without repeating items.",
    "knapsack": "Find the maximum value that fits the given capacity.",
    "kth": "Return the item with the requested zero-based rank.",
    "lcs_length": "Compute the length of the longest common contiguous substring.",
    "levenshtein": "Return the edit distance between two strings.",
    "lis": "Find the length of the longest increasing subsequence.",
    "max_sublist_sum": "Find the maximum sum of a contiguous sublist.",
    "mergesort": "Sort a list using merge sort and ensure recursion terminates.",
    "next_permutation": "Find the next lexicographic permutation.",
    "pascal": "Construct all entries in the first n rows of Pascal's triangle.",
    "possible_change": "Count the ways to make the total with the available coins.",
    "quicksort": "Return a sorted list containing every input element.",
    "sieve": "List the primes up to the specified upper bound.",
    "subsequences": "Enumerate all subsequences of the requested length.",
    "to_base": "Render an integer in the requested numeral base.",
}


def source(text):
    tree = ast.parse(text)
    # Exclude trailing prose and commented alternatives from both versions.
    tree.body = [
        node
        for node in tree.body
        if isinstance(node, (ast.FunctionDef, ast.Import, ast.ImportFrom))
    ]
    return ast.unparse(tree) + "\n"


def reference_edit(before, after):
    a, b = before.splitlines(), after.splitlines()
    if len(a) != len(b):
        raise ValueError("Expected a single-line substitution")
    (index,) = [i for i in range(len(a)) if a[i] != b[i]]
    for start in range(index, -1, -1):
        old = "\n".join(a[start : index + 1]).lstrip()
        new = "\n".join(b[start : index + 1]).lstrip()
        if old and before.count(old) == 1 and before.replace(old, new) == after:
            return json.dumps({"old": old, "new": new}, separators=(",", ":"))
    raise ValueError("No unambiguous replacement")


def stable_feedback(text):
    """unittest can print different generator addresses in the same failed assertion."""
    return re.sub(
        r"(<generator object [^<>\n]+ at )0x[0-9a-f]+(?:\[\d+ chars\][0-9a-f]*)?",
        r"\1<address>",
        text,
    )


def checks(name, tests):
    body = (
        "import unittest\nfrom solution import " + name + "\n\nclass Checks(unittest.TestCase):\n"
    )
    for i, (args, expected) in enumerate(tests):
        call = name + "(" + ", ".join(map(repr, args)) + ")"
        if name in ("flatten", "kheapsort"):
            call = f"list({call})"
        if name == "hanoi":
            call = f"list(map(list, {call}))"
        body += f"    def test_{i}(self):\n        self.assertEqual({call}, {expected!r})\n"
    return body


def demonstration(tar, name, issue):
    from repairloop.loop import repair

    def read(relative):
        return tar.extractfile(f"QuixBugs-{REVISION}/{relative}").read().decode()

    before = source(read(f"python_programs/{name}.py"))
    after = source(read(f"correct_python_programs/{name}.py"))
    edit = reference_edit(before, after)
    tests = [
        json.loads(line)
        for line in read(f"json_testcases/{name}.json").splitlines()
        if line.strip()
    ]
    files = {"solution.py": before}
    for case in tests:
        public = checks(name, [case])
        result = run_check(files, public, timeout=3)
        if result.status != "fail":
            continue
        other = [row for row in tests if row[0] != case[0]]
        if not other:
            return None
        task = Problem(
            f"quixbugs-{name}",
            REVISION,
            "train",
            issue,
            "solution.py",
            1,
            before.count("\n"),
            files,
            public,
            checks(name, other),
        )

        def teacher(messages):
            return {"choices": [{"message": {"content": edit}}]}

        teacher.model = f"reference:{REPO}@{REVISION}"
        trace = repair(task, teacher, policy="default", budget=1)
        if trace["status"] == "accepted":
            return trace
        return None
    return None


def ensure_archive(archive):
    if not archive.exists():
        url = f"https://codeload.github.com/{REPO}/tar.gz/{REVISION}"
        with urllib.request.urlopen(url, timeout=60) as stream:
            data = stream.read(20_000_000)
        if hashlib.sha256(data).hexdigest() != SHA256:
            raise ValueError("Unexpected upstream archive")
        archive.parent.mkdir(parents=True, exist_ok=True)
        archive.write_bytes(data)
    if hashlib.sha256(archive.read_bytes()).hexdigest() != SHA256:
        raise ValueError("Archive hash mismatch")


def main():
    os.environ.setdefault("MSWEA_SILENT_STARTUP", "1")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive", type=Path, default=Path(".cache/quixbugs.tgz"))
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    ensure_archive(args.archive)
    verified = []
    with tarfile.open(args.archive) as tar:
        for name, issue in TASKS.items():
            trace = demonstration(tar, name, issue)
            if trace:
                verified.append(trace)
            print(name, "verified" if trace else "excluded", flush=True)
    if not verified:
        raise RuntimeError("No validated examples. Check the sandbox.")
    with os.fdopen(os.open(args.out, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600), "w") as dest:
        for example in examples(verified):
            message = example["prompt"][-1]
            message["content"] = stable_feedback(message["content"])
            dest.write(json.dumps(example) + "\n")


if __name__ == "__main__":
    main()
