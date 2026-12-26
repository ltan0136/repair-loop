"""An optional, isolated Ruff pass over changed lines before final verification."""

import ast
import difflib
import subprocess
import tempfile
from pathlib import Path

from .sandbox import isolated_command


def _format(code, tool, start, end):
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        (root / "src").mkdir()
        (root / "check.py").touch()
        cmd = isolated_command(root, ["--ro-bind", str(tool.resolve(strict=True)), "/ruff"])
        cmd += [
            "/ruff",
            "format",
            "--no-cache",
            "--isolated",
            "--range",
            f"{start + 1}-{end + 1}",
            "--stdin-filename",
            "module.py",
            "-",
        ]
        try:
            proc = subprocess.run(
                cmd, input=code.encode(), capture_output=True, timeout=15, env={"PATH": "/usr/bin"}
            )
        except subprocess.TimeoutExpired as exc:
            raise ValueError("Formatter timed out") from exc
        if proc.returncode or not proc.stdout:
            raise ValueError("Ruff did not produce a formatted source")
        return proc.stdout.decode()


def format_changes(original: str, candidate: str, tool: Path) -> str:
    """No arbitrary commands or project settings. Refuse expansion beyond generated lines."""
    before = original.splitlines(keepends=True)
    after = candidate.splitlines(keepends=True)
    spans = [
        (i, j)
        for tag, _, _, i, j in difflib.SequenceMatcher(None, before, after).get_opcodes()
        if tag in ("replace", "insert")
    ]
    if len(spans) > 32:
        raise ValueError("Too many changed regions for automatic formatting")
    code = candidate
    for i, j in reversed(spans):
        lines = code.splitlines(keepends=True)
        code = _format(code, tool, i, j)
        if not code.startswith("".join(lines[:i])) or not code.endswith("".join(lines[j:])):
            raise ValueError("Formatter changed lines outside the repair")
    if ast.dump(ast.parse(candidate, type_comments=True)) != ast.dump(
        ast.parse(code, type_comments=True)
    ):
        raise ValueError("Formatter changed the syntax tree")
    return code
