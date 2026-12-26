"""Run two upstream Black tests against the complete pre-fix module and a local repair."""

import argparse
import hashlib
import json
import tarfile
import urllib.request
import zipfile
from pathlib import Path

from historical import MANIFEST, fetch
from original_patch import export
from review_pairs import reconstruct

from repairloop.sandbox import run_check

WHEELS = {
    "appdirs-1.4.4-py2.py3-none-any.whl": "a841dacd6b99318a741b166adb07e19ee71a274450e68237b4650ca1055ab128",
    "attrs-19.3.0-py2.py3-none-any.whl": "08a96c641c3a74e44eb59afb61a24f2cb9f4d7188748e76ba4bb5edfa3cb7d1c",
    "click-7.1.2-py2.py3-none-any.whl": "dacca89f4bfadd5de3d7489b7c8a566eee0d3676333fbb50030263894c38c0dc",
}
TESTS = ("test_empty", "test_empty_ff")


def require(path, digest, url=None):
    if not path.exists() and url:
        with urllib.request.urlopen(url, timeout=60) as response:
            data = response.read(2_000_000)
        if hashlib.sha256(data).hexdigest() != digest:
            raise ValueError(f"Download digest mismatch for {path.name}")
        path.write_bytes(data)
    if hashlib.sha256(path.read_bytes()).hexdigest() != digest:
        raise ValueError(f"Digest mismatch for {path.name}")


def sources(cache, assets, pin):
    assets.mkdir(exist_ok=True, parents=True)
    require(
        assets / "old.tgz",
        "30fc0c2955b363543b1511c7ef1a10ec544cdb52fa93741ba81aeef451e303c3",
        f"https://codeload.github.com/psf/black/tar.gz/{pin['buggy']}",
    )
    require(
        assets / "test_black.py",
        "01914e8cdbcac87d02880e2e816d5cf960463c95ef8a751d60fafb6885b5007d",
        f"https://raw.githubusercontent.com/psf/black/{pin['fixed']}/tests/test_black.py",
    )
    files = {"test_black.py": (assets / "test_black.py").read_text()}
    with tarfile.open(assets / "old.tgz") as tar:
        for item in tar:
            path = item.name.partition("/")[2]
            if item.isfile() and path.startswith("blib2to3/") and path.endswith((".py", ".txt")):
                files[path] = tar.extractfile(item).read().decode()
    for wheel, digest in WHEELS.items():
        require(assets / wheel, digest)
        with zipfile.ZipFile(assets / wheel) as z:
            for path in z.namelist():
                if path.endswith(".py"):
                    files[path] = z.read(path).decode()
    modules = {}
    for state in ("buggy", "fixed"):
        fetch(cache, "black-17", pin, state)
        modules[state] = (cache / f"black-17.{state}").read_text()
    return files, modules


def gate(files, modules):
    results = {}
    for test in TESTS:
        suite = f"""import unittest
from test_black import BlackTestCase

class Checks(unittest.TestCase):
    def test_target(self):
        BlackTestCase('{test}').debug()
"""
        reports = {
            name: run_check({**files, "black.py": module}, suite)
            for name, module in modules.items()
        }
        if (
            reports["buggy"].status != "fail"
            or reports["fixed"].status != "pass"
            or any(
                r.tests != reports["fixed"].tests or r.status not in ("fail", "pass")
                for r in reports.values()
            )
        ):
            raise ValueError(f"Invalid upstream check {test}: {reports}")
        results[test] = {name: r.status for name, r in reports.items()}
    return results


def main():
    from historical import problem

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("trace", type=Path)
    parser.add_argument("--cache", type=Path, default=Path(".cache/historical"))
    parser.add_argument("--assets", type=Path, default=Path(".cache/black"))
    args = parser.parse_args()
    trace = json.loads(args.trace.read_bytes())
    if trace["id"] != "bugsinpy-black-17":
        raise ValueError("Provide a Black 17 trace")
    pin = json.loads(MANIFEST.read_bytes())["black-17"]
    args.cache.mkdir(exist_ok=True, parents=True)
    export(trace, args.cache)
    files, modules = sources(args.cache, args.assets, pin)
    task = problem(args.cache, "black-17", pin)
    proposed = reconstruct(
        task,
        trace["policy"],
        {
            "edit": json.loads(trace["calls"][-1]["reply"]),
            "candidate_sha256": trace["attempts"][-1]["sha256"],
            "operation": trace["attempts"][-1].get("operation", "literal"),
        },
    )
    if modules["buggy"].count(task.excerpt) != 1:
        raise ValueError("Ambiguous source projection")
    modules["candidate"] = modules["buggy"].replace(
        task.excerpt, proposed[len(task.files[task.target]) - len(task.excerpt) :]
    )
    results = gate(files, modules)
    accepted = all(row["candidate"] == "pass" for row in results.values())
    print(
        json.dumps(
            {
                "model": trace["model"],
                "policy": trace["policy"],
                "candidate_sha256": hashlib.sha256(modules["candidate"].encode()).hexdigest(),
                "tests": results,
                "accepted": accepted,
            },
            indent=2,
        )
    )
    return 0 if accepted else 1


if __name__ == "__main__":
    raise SystemExit(main())
