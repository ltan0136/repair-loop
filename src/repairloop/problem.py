"""Snapshot a case once. Proposed edits always refer to this immutable base."""

import ast
import difflib
import hashlib
import json
import re
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class Problem:
    id: str
    base: str
    split: str
    issue: str
    target: str
    start: int
    end: int
    files: dict[str, str]
    public: str
    accept: str

    @classmethod
    def load(cls, root: Path):
        def read(path: Path) -> str:
            if path.is_symlink() or not path.is_file():
                raise ValueError(f"Expected a regular file: {path}")
            return path.read_bytes().decode("utf-8")

        meta = json.loads(read(root / "task.json"))
        src = root / "src"
        if src.is_symlink() or not src.is_dir():
            raise ValueError("Expected a source directory")
        files = {}
        for path in src.rglob("*"):
            name = path.relative_to(src).as_posix()
            if path.is_symlink() or not re.fullmatch(r"(?:\w+/)*\w+(?:\.py)?", name):
                raise ValueError(f"Unexpected path in source snapshot: {name}")
            if not path.is_dir():
                if path.suffix != ".py":
                    raise ValueError("Only Python sources are allowed in src")
                files[name] = read(path)
        task = cls(
            **meta, files=files, public=read(root / "public.py"), accept=read(root / "accept.py")
        )
        if task.split not in ("train", "dev", "test") or task.target not in files:
            raise ValueError("Unknown split or target")
        source = files[task.target]
        if "\r" in source or not source.endswith("\n"):
            raise ValueError("Expected LF-terminated source")
        if not 1 <= task.start <= task.end <= source.count("\n"):
            raise ValueError("Focus range must be inside the file")
        return task

    @property
    def fingerprint(self) -> str:
        payload = json.dumps(vars(self), sort_keys=True).encode()
        return hashlib.sha256(payload).hexdigest()

    @property
    def excerpt(self) -> str:
        lines = self.files[self.target].splitlines(keepends=True)
        return "".join(lines[self.start - 1 : self.end])

    def prompt(self, failure: str) -> str:
        return (
            f"Failing public test:\n{self.public}\nFailure:\n{failure}\n\n"
            f"Source excerpt from {self.target}:\n{self.excerpt}\n"
            f"Bug report: {self.issue}\n"
            "Find the smallest expression that causes this bug and replace it."
        )

    def suggested_lines(self) -> list[str]:
        """Find unique statements in the original scope, preferring issue vocabulary."""
        source = self.files[self.target]
        try:
            tree = ast.parse(source)
        except (SyntaxError, ValueError, RecursionError):
            return []
        lines = source.splitlines()
        excerpt = self.excerpt
        words = set(re.findall(r"\w+", self.issue.lower()))
        candidates = {}
        for node in ast.walk(tree):
            if not isinstance(node, ast.stmt) or not self.start <= node.lineno <= self.end:
                continue
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                continue
            if isinstance(node, ast.Expr) and isinstance(node.value, ast.Constant):
                continue
            line = lines[node.lineno - 1].strip()
            if line and excerpt.count(line) == 1:
                overlap = len(words.intersection(re.findall(r"\w+", line.lower())))
                candidates[node.lineno] = (overlap, line)
        if not candidates:
            return []
        # The first executable statement is also a useful insertion point for guards.
        first = min(candidates)
        ranked = sorted(candidates, key=lambda n: (-candidates[n][0], n))
        return [candidates[n][1] for n in [first] + [n for n in ranked if n != first][:4]]

    def apply(self, raw: str) -> str:
        data = json.loads(raw)
        if not isinstance(data, dict) or set(data) != {"old", "new"}:
            raise ValueError("Expected old and new strings only")
        old, new = data["old"], data["new"]
        if not isinstance(old, str) or not isinstance(new, str) or not old:
            raise ValueError("Copy a nonempty source substring into old")
        excerpt = self.excerpt
        if excerpt.count(old) != 1 or excerpt.find(old) != excerpt.rfind(old):
            raise ValueError("old must match exactly one location in the original excerpt")
        if old == new:
            raise ValueError("No change. new must fix the bug.")
        if "\r" in new or "\0" in new:
            raise ValueError("Expected LF text without NUL")
        lines = self.files[self.target].splitlines(keepends=True)
        lines[self.start - 1 : self.end] = [excerpt.replace(old, new, 1)]
        candidate = "".join(lines)
        if candidate and not candidate.endswith("\n"):
            raise ValueError("Keep the final LF")
        candidate.encode("utf-8")
        return candidate

    def patch(self, candidate: str) -> str:
        return "".join(
            difflib.unified_diff(
                self.files[self.target].splitlines(keepends=True),
                candidate.splitlines(keepends=True),
                fromfile="a/" + self.target,
                tofile="b/" + self.target,
            )
        )
