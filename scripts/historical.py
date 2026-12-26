"""Rebuild localized BugsInPy regressions from pinned pre-fix and fixed source files."""

import argparse
import concurrent.futures
import hashlib
import json
import textwrap
import urllib.request
from pathlib import Path

from historical_specs import CASES

from repairloop.problem import Problem
from repairloop.sandbox import run_check

MANIFEST = Path(__file__).parent / "fixtures" / "historical.json"


def fetch(cache, name, pin, version):
    path = cache / f"{name}.{version}"
    if path.is_file():
        data = path.read_bytes()
    else:
        url = f"https://raw.githubusercontent.com/{pin['repo']}/{pin[version]}/{pin['file']}"
        with urllib.request.urlopen(url, timeout=60) as response:
            data = response.read(3_000_000)
    if hashlib.sha256(data).hexdigest() != pin[f"{version}_sha256"]:
        raise ValueError(f"{name}: unexpected source hash")
    if not path.exists():
        path.write_bytes(data)
    start, end = pin[f"{version}_lines"]
    code = "\n".join(data.decode("utf-8").splitlines()[start - 1 : end]) + "\n"
    return code if name == "scrapy-02" else textwrap.dedent(code)


def checks(name, script):
    extra = {"luigi-24": "_dict_arg", "youtube-dl-28": "_htmlentity_transform"}.get(name)
    imports = "import unittest\nfrom solution import *\n"
    if extra:
        imports += f"from solution import {extra}\n"
    return (
        imports
        + "\nclass Checks(unittest.TestCase):\n    def test_issue(self):\n"
        + textwrap.indent(script, "        ")
        + "\n"
    )


def problem(cache, name, pin):
    spec = CASES[name]
    prelude = spec.prelude + "\n" if spec.prelude else ""
    source = prelude + fetch(cache, name, pin, "buggy")
    return Problem(
        f"bugsinpy-{name}",
        pin["buggy"],
        "test",
        spec.issue,
        "solution.py",
        prelude.count("\n") + 1,
        source.count("\n"),
        {"solution.py": source},
        checks(name, spec.public),
        checks(name, spec.accept),
    )


def prepare(cache, root, name, pin):
    spec = CASES[name]
    prelude = spec.prelude + "\n" if spec.prelude else ""
    task = problem(cache, name, pin)
    source = task.files[task.target]
    reference = prelude + fetch(cache, name, pin, "fixed")
    if source == reference:
        raise ValueError(f"{name}: identical sources")
    base = root / "cases" / name
    suites = {
        base / "public.py": task.public,
        base / "accept.py": task.accept,
        root / "audit" / f"{name}.py": checks(name, spec.audit),
    }
    for path, text in suites.items():
        before = run_check({"solution.py": source}, text)
        after = run_check({"solution.py": reference}, text)
        if before.status != "fail" or after.status != "pass" or before.tests != after.tests:
            raise ValueError(
                f"{name}/{path.name}: {before.status} → {after.status}\n{after.detail[-380:]}"
            )
    (base / "src").mkdir(parents=True)
    (base / "src" / "solution.py").write_bytes(source.encode())
    meta = {k: v for k, v in vars(task).items() if k not in ("files", "public", "accept")}
    (base / "task.json").write_text(json.dumps(meta, indent=2) + "\n", encoding="utf-8")
    for path, text in suites.items():
        path.write_bytes(text.encode())
    if Problem.load(base) != task:
        raise ValueError("Snapshot round trip failed")
    return {
        "case_sha256": task.fingerprint,
        "audit_sha256": hashlib.sha256(checks(name, spec.audit).encode()).hexdigest(),
        "reference_source_sha256": hashlib.sha256(reference.encode()).hexdigest(),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cache", type=Path, default=Path(".cache/historical"))
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    pins = json.loads(MANIFEST.read_bytes())
    if pins.keys() != CASES.keys():
        raise ValueError("Fixture list differs from the pinned manifest")
    args.cache.mkdir(parents=True, exist_ok=True)
    args.out.mkdir(parents=True, exist_ok=False, mode=0o700)
    (args.out / "audit").mkdir()
    results = {}
    with concurrent.futures.ThreadPoolExecutor(3) as pool:
        jobs = {
            name: pool.submit(prepare, args.cache, args.out, name, pin)
            for name, pin in pins.items()
        }
        for name, job in jobs.items():
            try:
                results[name] = job.result()
            except Exception as exc:
                print(name, exc, flush=True)
    if len(results) != len(pins):
        raise SystemExit(f"Invalid experiment. Verified only {len(results)}/{len(pins)} cases")
    (args.out / "verified.json").write_text(json.dumps(results, indent=2) + "\n", encoding="utf-8")
    print(f"Verified {len(results)} pre-fix and fixed pairs, three suites per pair")


if __name__ == "__main__":
    main()
