"""Prepare a post-hoc, two-failure job using complete Black modules and upstream tests."""

import argparse
import json
from pathlib import Path

from black_gate import TESTS, sources
from historical import CASES, MANIFEST

from repairloop.job import Job, localize
from repairloop.sandbox import run_check


def suite(public):
    return (
        "import unittest\nfrom black import decode_bytes, format_str\n\nclass Checks(unittest.TestCase):\n    def test_behavior(self):\n        "
        + public
        + "\n"
    )


def prepare(root, cache, assets):
    pin = json.loads(MANIFEST.read_bytes())["black-17"]
    cache.mkdir(exist_ok=True, parents=True)
    files, modules = sources(cache, assets, pin)
    upstream = files.pop("test_black.py")
    spec = CASES["black-17"]
    case_files = {
        "public-1.py": suite(spec.public),
        "accept-1.py": suite(spec.accept.replace("\n", "\n        ")),
        "public-2.py": suite("self.assertEqual(format_str('', line_length=80), '')"),
        "accept-2.py": suite(
            "self.assertEqual(format_str('', line_length=120), '')\n        self.assertEqual(format_str('x=1', line_length=88), 'x = 1\\n')"
        ),
        "integration.py": upstream
        + "\n\nclass Checks(unittest.TestCase):\n"
        + "".join(
            f"    def test_{i}(self):\n        BlackTestCase('{name}').debug()\n"
            for i, name in enumerate(TESTS)
        ),
    }
    meta = {
        "id": "black-empty-inputs",
        "base": pin["buggy"],
        "target": "black.py",
        "issues": [
            spec.issue,
            "Formatting empty Python text must return empty text. Keep parsing nonempty code with or without a trailing newline.",
        ],
    }
    for name, suite_text in case_files.items():
        before = run_check({**files, "black.py": modules["buggy"]}, suite_text)
        after = run_check({**files, "black.py": modules["fixed"]}, suite_text)
        if before.status != "fail" or after.status != "pass" or before.tests != after.tests:
            raise ValueError(f"{name}: {before}, {after}")
        if name.startswith("public-") and not localize(modules["buggy"], "black.py", before.detail):
            raise ValueError("Public failure cannot be localized")
    root.mkdir(parents=True, exist_ok=False, mode=0o700)
    for name, text in {**files, "black.py": modules["buggy"]}.items():
        path = root / "src" / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
    for name, text in case_files.items():
        (root / name).write_text(text, encoding="utf-8")
    (root / "job.json").write_text(json.dumps(meta, indent=2) + "\n")
    job = Job.load(root)
    print(f"{job.id}: verified {len(job.stages)} stages plus upstream integration checks")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--cache", type=Path, default=Path(".cache/historical"))
    parser.add_argument("--assets", type=Path, default=Path(".cache/black"))
    args = parser.parse_args()
    prepare(args.out, args.cache, args.assets)


if __name__ == "__main__":
    main()
