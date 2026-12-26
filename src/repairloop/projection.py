"""Restore a sandboxed edit to its pinned source file, without copying fixture stubs."""

import ast
import difflib
import hashlib
import textwrap
from pathlib import PurePosixPath

from .problem import Problem


def original_patch(
    task: Problem,
    candidate: str,
    original: bytes,
    *,
    path: str,
    digest: str,
    lines: tuple[int, int],
) -> str:
    if hashlib.sha256(original).hexdigest() != digest:
        raise ValueError("Original file differs from the pinned pre-fix revision")
    if (
        PurePosixPath(path).is_absolute()
        or ".." in PurePosixPath(path).parts
        or not path.endswith(".py")
        or any(c.isspace() for c in path)
    ):
        raise ValueError("Invalid repository path")
    full = original.decode("utf-8").splitlines(keepends=True)
    start, end = lines
    if not 1 <= start <= end <= len(full):
        raise ValueError("Original source lines out of bounds")
    block = "".join(full[start - 1 : end])
    prefix = "".join(task.files[task.target].splitlines(keepends=True)[: task.start - 1])
    if (
        not candidate.startswith(prefix)
        or task.files[task.target] != prefix + task.excerpt
        or not candidate.endswith("\n")
    ):
        raise ValueError("Expected an unchanged prelude followed by the editable region")
    pad = "" if block == task.excerpt else block[: len(block) - len(block.lstrip(" "))]
    if textwrap.indent(task.excerpt, pad) != block:
        raise ValueError("Excerpt is not reversible at these lines")
    replacement = textwrap.indent(candidate[len(prefix) :], pad)
    changed = full[: start - 1] + replacement.splitlines(keepends=True) + full[end:]
    if changed == full:
        raise ValueError("Empty repository patch")
    ast.parse("".join(changed), filename=path)
    return "".join(difflib.unified_diff(full, changed, fromfile=f"a/{path}", tofile=f"b/{path}"))
