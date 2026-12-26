"""Recover a local helper's contract from a reviewed pre-fix Python module."""

import ast
import json
from dataclasses import dataclass

from .problem import Problem


@dataclass(frozen=True)
class Helper:
    call: str
    contract: str
    defaults: tuple[tuple[str, str], ...]
    identity_names: tuple[str, ...]

    def feedback(self, reply: str) -> str:
        """Flag an explicit literal matching the declaration. Do not evaluate code."""
        try:
            edit = json.loads(reply)
            if not isinstance(edit, dict) or edit.get("old") != self.call:
                return ""
            expr = ast.parse(edit["new"].strip(), mode="eval").body
        except (AttributeError, KeyError, SyntaxError, ValueError, RecursionError):
            return ""
        if (
            not isinstance(expr, ast.Call)
            or ast.unparse(expr.func) != self.call.split("(")[0].strip()
        ):
            return ""
        matches = [
            f"{kw.arg}={ast.unparse(kw.value)}"
            for kw in expr.keywords
            if isinstance(kw.value, ast.Constant)
            and (kw.arg, ast.unparse(kw.value)) in self.defaults
        ]
        if not matches:
            return ""
        hint = f"\n{', '.join(matches)} repeats the declared default. Use a different value."
        if self.identity_names:
            hint += " The caller checks these names by identity: " + ", ".join(self.identity_names)
        return hint


def single_helper(task: Problem) -> Helper | None:
    """Require one unique direct call omitting an optional keyword argument."""
    source = task.files[task.target]
    try:
        tree = ast.parse(source)
    except (SyntaxError, ValueError, RecursionError):
        return None
    definitions = {}
    for fn in tree.body:
        if isinstance(fn, (ast.FunctionDef, ast.AsyncFunctionDef)):
            definitions[fn.name] = None if fn.name in definitions else fn
    choices = []
    for node in ast.walk(tree):
        if not (
            isinstance(node, ast.Call)
            and isinstance(node.func, ast.Name)
            and task.start <= node.lineno <= node.end_lineno <= task.end
        ):
            continue
        fn = definitions.get(node.func.id)
        if (
            fn is None
            or task.start <= fn.lineno <= task.end
            or any(isinstance(a, ast.Starred) for a in node.args)
            or any(kw.arg is None for kw in node.keywords)
        ):
            continue
        args = fn.args
        supplied = {kw.arg for kw in node.keywords}
        positional = args.posonlyargs + args.args
        first = max(len(node.args), len(args.posonlyargs), len(positional) - len(args.defaults))
        optional = (
            dict(
                zip(
                    (a.arg for a in positional[first:]),
                    args.defaults[first - len(positional) :],
                    strict=True,
                )
            )
            if first < len(positional)
            else {}
        )
        optional.update(
            (a.arg, value)
            for a, value in zip(args.kwonlyargs, args.kw_defaults, strict=True)
            if value is not None
        )
        if not optional.keys() - supplied:
            continue
        text = ast.get_source_segment(source, node)
        if not text or len(text) > 240 or task.excerpt.count(text) != 1:
            continue
        signature = f"{fn.name}({ast.unparse(args)})"
        doc = ast.get_docstring(fn) or ""
        defaults = tuple(
            (name, ast.unparse(value))
            for name, value in optional.items()
            if name not in supplied and isinstance(value, ast.Constant)
        )
        identities = {
            right.id
            for test in ast.walk(tree)
            if isinstance(test, ast.Compare) and task.start <= test.lineno <= task.end
            for op, right in zip(test.ops, test.comparators, strict=True)
            if isinstance(op, (ast.Is, ast.IsNot)) and isinstance(right, ast.Name)
        }
        choices.append(
            Helper(text, f"{signature[:240]}\n{doc[:400]}", defaults, tuple(sorted(identities)[:5]))
        )
        if len(choices) > 1:
            return None
    return choices[0] if choices else None
