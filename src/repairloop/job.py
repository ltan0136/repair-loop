"""Stage repairs inside one approved source file, then verify and release one patch."""

import ast
import hashlib
import json
import re
from dataclasses import dataclass, replace
from pathlib import Path

from .adaptive import apply_edit
from .formatting import format_changes
from .loop import repair
from .problem import Problem
from .sandbox import run_check


@dataclass(frozen=True)
class Stage:
    issue: str
    public: str
    accept: str


@dataclass(frozen=True)
class Job:
    id: str
    base: str
    target: str
    files: dict[str, str]
    stages: tuple[Stage, ...]
    integration: str

    @classmethod
    def load(cls, root: Path):
        def read(path):
            if path.is_symlink() or not path.is_file():
                raise ValueError("Expected regular job inputs")
            return path.read_bytes().decode()

        meta = json.loads(read(root / "job.json"))
        src = root / "src"
        if src.is_symlink() or not src.is_dir():
            raise ValueError("Expected a regular src directory")
        files = {}
        for p in src.rglob("*"):
            name = p.relative_to(src).as_posix()
            if p.is_symlink() or not re.fullmatch(r"(?:[\w-]+/)*[\w-]+(?:\.(?:py|txt))?", name):
                raise ValueError("Unexpected job path")
            if not p.is_dir():
                if p.suffix not in (".py", ".txt"):
                    raise ValueError("Only .py and .txt inputs are supported")
                files[name] = read(p)
        stages = tuple(
            Stage(issue, read(root / f"public-{i}.py"), read(root / f"accept-{i}.py"))
            for i, issue in enumerate(meta["issues"], 1)
        )
        return cls(
            meta["id"], meta["base"], meta["target"], files, stages, read(root / "integration.py")
        )


def localize(source: str, target: str, detail: str):
    """Use only the innermost public traceback frame in the authorized file."""
    frames = re.findall(r'File "/src/' + re.escape(target) + r'", line (\d+)', detail)
    if not frames:
        return None
    line = int(frames[-1])
    functions = [
        fn
        for fn in ast.walk(ast.parse(source))
        if isinstance(fn, (ast.FunctionDef, ast.AsyncFunctionDef))
        and fn.lineno <= line <= fn.end_lineno
    ]
    if not functions:
        return None
    fn = min(functions, key=lambda item: item.end_lineno - item.lineno)
    return max(fn.lineno, line - 22), min(fn.end_lineno, line + 22)


def accepted_source(problem, trace):
    reply = trace["calls"][-1]["reply"]
    final = trace["attempts"][-1]
    if trace["policy"] in ("adaptive", "contextual", "grounded"):
        source, op = apply_edit(problem, reply, allow_entry=final["operation"] == "entry")
        if op != final["operation"]:
            raise ValueError("Unexpected operation")
    else:
        source = problem.apply(reply)
    if hashlib.sha256(source.encode()).hexdigest() != final["sha256"]:
        raise ValueError("Candidate digest mismatch")
    return source


def run_job(
    job: Job, chat, *, policy="grounded", budget=2, run=run_check, ruff: Path | None = None
):
    if (
        not 1 <= len(job.stages) <= 8
        or job.target not in job.files
        or not job.target.endswith(".py")
        or not job.files[job.target].endswith("\n")
    ):
        raise ValueError("Expected 1–8 stages and an authorized Python source")
    files = dict(job.files)
    result = {
        "id": job.id,
        "base": job.base,
        "target": job.target,
        "stages": [],
        "integration_sha256": hashlib.sha256(job.integration.encode()).hexdigest(),
    }

    def stop(status):
        return {**result, "status": status}

    checks = []
    for index, stage in enumerate(job.stages, 1):
        baseline = run(files, stage.public)
        if baseline.status != "fail":
            return stop("not_reproduced" if baseline.status == "pass" else "public_unavailable")
        scope = localize(files[job.target], job.target, baseline.detail)
        if not scope:
            return stop("unlocalized")
        case = Problem(
            f"{job.id}-{index}",
            job.base,
            "test",
            stage.issue,
            job.target,
            *scope,
            files,
            stage.public,
            stage.accept,
        )
        trace = repair(case, chat, policy=policy, budget=budget, run=run)
        trace.pop("patch", None)
        trace["lines"] = list(scope)
        result["stages"].append(trace)
        if trace["status"] != "accepted":
            return stop(trace["status"])
        files = {**files, job.target: accepted_source(case, trace)}
        for suite, label in ((stage.public, "public_base"), (stage.accept, "accept_base")):
            checks.append((case.files, suite, trace[label]["count"]))

    # Final verification is terminal. No failure from this point returns to the agent.
    if ruff is not None:
        raw = files[job.target]
        formatted = format_changes(job.files[job.target], raw, ruff)
        result["format"] = {
            "tool": "ruff",
            "input_sha256": hashlib.sha256(raw.encode()).hexdigest(),
            "output_sha256": hashlib.sha256(formatted.encode()).hexdigest(),
        }
        files = {**files, job.target: formatted}
    for prior, suite, count in checks:
        base_check = run(prior, suite)
        verdict = run(files, suite)
        if (
            base_check.status != "fail"
            or base_check.tests != verdict.tests
            or len(verdict.tests) != count
        ):
            return stop("acceptance_invalid")
        if verdict.status != "pass":
            return stop("regression" if verdict.status == "fail" else "acceptance_invalid")
    before = run(job.files, job.integration)
    after = run(files, job.integration)
    result["integration"] = {"before": before.summary(), "after": after.summary()}
    if (
        before.status != "fail"
        or before.tests != after.tests
        or not before.tests
        or after.status not in ("pass", "fail")
    ):
        return stop("acceptance_invalid")
    if after.status != "pass":
        return stop("rejected")
    result["patch"] = replace(case, files=job.files).patch(files[job.target])
    return stop("accepted")
