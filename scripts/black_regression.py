"""Check each upstream BlackTestCase method separately on three complete source snapshots."""

import argparse
import ast
import hashlib
import json
import tarfile
from collections import Counter
from pathlib import Path

from black_gate import sources
from historical import MANIFEST

from repairloop.sandbox import run_check


def compare_modules(cache, assets, candidate, python_root=None):
    pin = json.loads(MANIFEST.read_bytes())["black-17"]
    cache.mkdir(parents=True, exist_ok=True)
    files, modules = sources(cache, assets, pin)
    tests = files.pop("test_black.py")
    with tarfile.open(assets / "old.tgz") as tar:
        for item in tar:
            path = item.name.partition("/")[2]
            if item.isfile() and (path == "setup.py" or path.startswith("tests/")):
                files[path] = tar.extractfile(item).read().decode()
    files["tests/__init__.py"] = ""
    files["tests/test_black.py"] = tests
    modules["candidate"] = candidate.read_text()
    container = next(
        n
        for n in ast.parse(tests).body
        if isinstance(n, ast.ClassDef) and n.name == "BlackTestCase"
    )
    names = sorted(
        n.name
        for n in container.body
        if isinstance(n, ast.FunctionDef) and n.name.startswith("test_")
    )
    results = {}
    for name in names:
        suite = f"""import unittest
from tests.test_black import BlackTestCase

class Checks(unittest.TestCase):
    def test_upstream(self):
        BlackTestCase('{name}').debug()
"""
        results[name] = {}
        for label, src in modules.items():
            check = run_check(
                {**files, "black.py": src}, suite, timeout=40, python_root=python_root
            )
            results[name][label] = check.status
    if not names:
        raise RuntimeError("No upstream tests")
    return {
        "methods": len(names),
        "module_sha256": {k: hashlib.sha256(v.encode()).hexdigest() for k, v in modules.items()},
        "counts": {label: dict(Counter(r[label] for r in results.values())) for label in modules},
        "candidate_regressions": [
            name for name, r in results.items() if r["buggy"] == "pass" and r["candidate"] != "pass"
        ],
        "candidate_fixes": [
            name for name, r in results.items() if r["buggy"] == "fail" and r["candidate"] == "pass"
        ],
        "nonunanimous_or_failing": {
            name: r for name, r in results.items() if set(r.values()) != {"pass"}
        },
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("candidate", type=Path, help="Patched copy of the pinned black.py")
    parser.add_argument("--cache", type=Path, default=Path(".cache/historical"))
    parser.add_argument("--assets", type=Path, default=Path(".cache/black"))
    parser.add_argument(
        "--python-root", type=Path, help="Optional clean standalone Python installation (read-only)"
    )
    args = parser.parse_args()
    result = compare_modules(args.cache, args.assets, args.candidate, args.python_root)
    print(json.dumps(result, indent=2))
    if (
        any(set(counts) - {"pass", "fail"} for counts in result["counts"].values())
        or result["counts"]["fixed"].get("pass", 0) != result["methods"]
        or not result["counts"]["buggy"].get("fail", 0)
    ):
        return 2
    return 0 if result["counts"]["candidate"].get("pass", 0) == result["methods"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
