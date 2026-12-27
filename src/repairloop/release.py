"""Recheck independently prepared edits against one immutable multi-file release."""

import hashlib
import json
import re
from pathlib import Path

from .job import accepted_source
from .problem import Problem
from .sandbox import run_check


def _read(path: Path) -> str:
    if path.is_symlink() or not path.is_file():
        raise ValueError(f"Expected a regular file: {path}")
    return path.read_bytes().decode("utf-8")


def _unique(items):
    result = {}
    for key, value in items:
        if key in result:
            raise ValueError(f"Repeated field: {key}")
        result[key] = value
    return result


def _load(root: Path):
    manifest = json.loads(_read(root / "release.json"), object_pairs_hook=_unique)
    if not isinstance(manifest, dict) or set(manifest) != {"id", "components"}:
        raise ValueError("Expected a release id and components")
    entries = manifest["components"]
    if not isinstance(entries, list) or not 2 <= len(entries) <= 12:
        raise ValueError("Expected 2 to 12 components")
    tasks = {}
    targets = set()
    for entry in entries:
        if not isinstance(entry, dict) or set(entry) != {"case", "owner"}:
            raise ValueError("Each component needs a case and owner")
        key = entry["case"]
        if not isinstance(key, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", key):
            raise ValueError("Use direct child case directories")
        if not all(
            isinstance(s, str) and s.strip() and s.isprintable()
            for s in (entry["owner"], manifest["id"])
        ):
            raise ValueError("Expected owner and release labels")
        if key in tasks or (root / key).is_symlink():
            raise ValueError("Expected distinct regular case directories")
        task = Problem.load(root / key)
        if (
            task.id != key
            or task.target in targets
            or not isinstance(task.base, str)
            or not task.base.strip()
        ):
            raise ValueError("Use matching case ids, a pinned base and distinct targets")
        if tasks:
            first = next(iter(tasks.values()))
            if (task.base, task.split, task.files) != (first.base, first.split, first.files):
                raise ValueError("All components must share the exact source snapshot and split")
        targets.add(task.target)
        tasks[key] = task
    return manifest, tasks, _read(root / "integration.py")


def _submission(folder: Path, task: Problem, audit: str | None):
    if folder.is_symlink() or (folder.exists() and not folder.is_dir()):
        raise ValueError("Expected a regular submission directory")
    inputs = [folder / "trace.json", folder / "edit.json"]
    present = [p for p in inputs if p.exists() or p.is_symlink()]
    if not present:
        return None
    if len(present) != 1:
        raise ValueError(f"Ambiguous proposal for {task.id}")
    path = present[0]
    raw = _read(path)
    record = json.loads(raw, object_pairs_hook=_unique)
    if not isinstance(record, dict) or record.get("case_sha256") != task.fingerprint:
        raise ValueError(f"Stale proposal for {task.id}")
    if path.name == "edit.json":
        if set(record) != {"case_sha256", "old", "new"}:
            raise ValueError("Expected a scoped edit")
        source = task.apply(json.dumps({"old": record["old"], "new": record["new"]}))
    else:
        if (
            record.get("status") != "accepted"
            or record.get("id") != task.id
            or record.get("base") != task.base
            or record.get("split") != task.split
            or record.get("policy")
            not in ("default", "recover", "adaptive", "contextual", "grounded")
        ):
            raise ValueError(f"Expected an accepted localized trace for {task.id}")
        if "audit_sha256" in record and (
            audit is None or hashlib.sha256(audit.encode()).hexdigest() != record["audit_sha256"]
        ):
            raise ValueError(f"Missing or changed audit for {task.id}")
        source = accepted_source(task, record)
    if not source or source == task.files[task.target]:
        raise ValueError("Expected a nonempty change")
    return source, hashlib.sha256(raw.encode()).hexdigest()


def _verdict(before, after, *, reproduction=True):
    if (
        not before.tests
        or before.tests != after.tests
        or before.status not in ("fail", "pass")
        or after.status not in ("fail", "pass")
        or (reproduction and before.status != "fail")
    ):
        return "invalid"
    return "pass" if after.status == "pass" else "fail"


def verify_release(root: Path, submissions: Path, *, run=run_check) -> dict:
    """Never trust a reported pass. Only the combined, independently retested patch can leave."""
    if not submissions.is_dir() or submissions.is_symlink() or root.is_symlink():
        raise ValueError("Expected regular release and submission directories")
    manifest, tasks, integration = _load(root)
    if any(p.name not in tasks for p in submissions.iterdir()):
        raise ValueError("Unexpected submission in release")
    audits = {}
    proposals = {}
    for key, task in tasks.items():
        path = root / key / "audit.py"
        if path.exists() or path.is_symlink():
            audits[key] = _read(path).replace("\r\n", "\n").replace("\r", "\n")
        proposals[key] = _submission(submissions / key, task, audits.get(key))
    first = next(iter(tasks.values()))
    result = {
        "schema": "repair-loop/release-v1",
        "id": manifest["id"],
        "base": first.base,
        "integration_sha256": hashlib.sha256(integration.encode()).hexdigest(),
        "components": [],
        "combined": [],
    }
    combined = dict(first.files)
    suites = []
    for entry in manifest["components"]:
        key = entry["case"]
        task = tasks[key]
        row = {**entry, "target": task.target, "case_sha256": task.fingerprint, "checks": {}}
        result["components"].append(row)
        if proposals[key] is None:
            row["status"] = "missing"
            continue
        source, row["submission_sha256"] = proposals[key]
        row["candidate_sha256"] = hashlib.sha256(source.encode()).hexdigest()
        isolated = {**first.files, task.target: source}
        combined[task.target] = source
        checks = {"public": task.public, "independent": task.accept}
        if key in audits:
            checks["audit"] = audits[key]
            row["audit_sha256"] = hashlib.sha256(audits[key].encode()).hexdigest()
        for label, suite in checks.items():
            baseline = run(first.files, suite)
            candidate = run(isolated, suite)
            suites.append((key, label, suite, baseline))
            row["checks"][label] = {
                "base": baseline.summary(),
                "candidate": candidate.summary(),
                "verdict": _verdict(baseline, candidate),
            }
        verdicts = {c["verdict"] for c in row["checks"].values()}
        row["status"] = (
            "invalid" if "invalid" in verdicts else "rejected" if "fail" in verdicts else "ready"
        )

    statuses = {row["status"] for row in result["components"]}
    for status in ("invalid", "rejected", "missing"):
        if status in statuses:
            return {**result, "status": status}

    suites.append((None, "integration", integration, run(first.files, integration)))
    for key, label, suite, baseline in suites:
        actual = run(combined, suite)
        result["combined"].append(
            {
                "case": key,
                "suite": label,
                "base": baseline.summary(),
                "candidate": actual.summary(),
                "verdict": _verdict(baseline, actual, reproduction=key is not None),
            }
        )
    outcomes = {row["verdict"] for row in result["combined"]}
    if outcomes != {"pass"}:
        return {**result, "status": "invalid" if "invalid" in outcomes else "conflict"}
    patch = "".join(task.patch(combined[task.target]) for task in tasks.values())
    return {
        **result,
        "status": "ready_for_review",
        "patch": patch,
        "patch_sha256": hashlib.sha256(patch.encode()).hexdigest(),
    }


def release(args):
    for path in (args.bundle, args.submissions):
        if args.out.resolve().is_relative_to(path.resolve()):
            raise ValueError("Write release results outside both inputs")
    args.out.mkdir(mode=0o700, parents=True, exist_ok=False)
    result = verify_release(args.bundle, args.submissions)
    patch = result.pop("patch", None)
    (args.out / "release.json").write_bytes((json.dumps(result, indent=2) + "\n").encode())
    for row in result["components"]:
        print(f"{row['case']} [{row['owner']}] {row['status']}")
    print(f"{result['id']} {result['status']}")
    if patch is not None:
        staging = args.out / ".release.tmp"
        staging.write_bytes(patch.encode())
        staging.replace(args.out / "release.patch")
        return 0
    return 2 if result["status"] == "invalid" else 1
