"""Plan retries from the original Python scope. Never inspect acceptance contents."""

import ast
import json
import textwrap
from dataclasses import dataclass

from minisweagent.agents.default import DefaultAgent

from .problem import Problem


@dataclass(frozen=True)
class Scope:
    signature: str
    entry: int
    decisions: tuple[str, ...]
    generator: bool
    code: str


def scope_of(task: Problem) -> Scope | None:
    """Only target a single visible function with a block body."""
    try:
        tree = ast.parse(task.files[task.target])
    except (SyntaxError, ValueError, RecursionError):
        return None
    functions = [
        fn
        for fn in ast.walk(tree)
        if isinstance(fn, (ast.FunctionDef, ast.AsyncFunctionDef))
        and task.start <= fn.lineno <= task.end
    ]
    if len(functions) != 1:
        return None
    fn = functions[0]
    body = fn.body[1:] if ast.get_docstring(fn) is not None else fn.body
    if not body:
        return None
    first = min([body[0].lineno, *(d.lineno for d in getattr(body[0], "decorator_list", []))])
    if first <= fn.lineno or first > task.end:
        return None
    if ast.get_docstring(fn) is not None and first <= fn.body[0].end_lineno:
        return None
    lines = task.files[task.target].splitlines()
    args = fn.args
    positional = args.posonlyargs + args.args
    defaults = list(zip(positional[-len(args.defaults) :], args.defaults, strict=False))
    defaults.extend(zip(args.kwonlyargs, args.kw_defaults, strict=True))
    optional = {
        arg.arg
        for arg, value in defaults
        if isinstance(value, ast.Constant) and value.value is None
    }
    decisions = []
    for node in ast.walk(fn):
        if isinstance(node, (ast.If, ast.IfExp, ast.While)):
            test = node.test
            if isinstance(test, ast.UnaryOp) and isinstance(test.op, ast.Not):
                test = test.operand
            if (
                isinstance(test, ast.Name)
                and test.id in optional
                and first <= test.lineno <= task.end
            ):
                line = lines[test.lineno - 1].strip()
                if task.excerpt.count(line) == 1:
                    decisions.append(line)
    stop = min(fn.end_lineno or task.end, task.end)
    code = "\n".join(lines[first - 1 : stop])
    return Scope(
        lines[fn.lineno - 1].strip(),
        first,
        tuple(decisions),
        any(isinstance(n, (ast.Yield, ast.YieldFrom)) for n in ast.walk(fn)),
        code,
    )


def apply_edit(task: Problem, raw: str, allow_entry: bool) -> tuple[str, str]:
    """Attach a generated block to a known scope. Keep all exact-match checks."""
    data = json.loads(raw)
    if allow_entry:
        if (
            not isinstance(data, dict)
            or set(data) != {"old", "new"}
            or data["old"] != "<entry>"
            or not isinstance(data["new"], str)
        ):
            raise ValueError("This retry requires an entry block")
        scope = scope_of(task)
        block = textwrap.dedent(data["new"]).strip("\n")
        if not scope or not block.strip() or "\r" in block or "\0" in block:
            raise ValueError("Expected a nonempty, relative Python block in a visible function")
        lines = task.files[task.target].splitlines(keepends=True)
        anchor = lines[scope.entry - 1]
        pad = anchor[: len(anchor) - len(anchor.lstrip())]
        if not pad:
            raise ValueError("No indented function body")
        lines.insert(scope.entry - 1, textwrap.indent(block, pad) + "\n")
        candidate = "".join(lines)
        candidate.encode("utf-8")
        return candidate, "entry"

    source = task.apply(raw)
    old, new = data["old"], data["new"]
    if "\n" in new:
        pad = task.excerpt.partition(old)[0].rpartition("\n")[-1]
        if pad and not pad.strip():
            try:
                ast.parse(source)
            except (SyntaxError, ValueError, RecursionError):
                fixed = new.replace("\n", "\n" + pad)
                result = task.apply(json.dumps({"old": old, "new": fixed}))
                try:
                    ast.parse(result)
                except (SyntaxError, ValueError, RecursionError):
                    pass
                else:
                    return result, "reindent"
    return source, "literal"


class AdaptiveAgent(DefaultAgent):
    """After a failure, change the available operation, retaining the original call budget."""

    def query(self):
        if self.n_calls and self.n_calls < self.config.step_limit:
            task = self.env.problem
            scope = scope_of(task)
            prior = self.messages[-2]["content"][:550]
            feedback = self.messages[-1]["content"][-700:]
            system = self.messages[0]
            source = task.excerpt
            instruction = (
                "Fix the original source. Choose a different, unique expression to replace."
            )
            if scope:
                source = scope.signature + "\n" + scope.code
                if scope.decisions:
                    options = "\n".join(scope.decisions)
                    instruction = (
                        f"Boolean tests of optional parameters defaulting to None:\n{options}\n"
                        "If omission differs from false values, test identity with None. Change "
                        "only the condition on a single original line. Keep the loop body intact. "
                        "Copy that entire line without indentation as old and the fixed line as new."
                    )
                else:
                    source = scope.signature
                    prior = (
                        prior
                        if self.n_calls > 1
                        else "The change inside the function did not resolve the issue."
                    )
                    system = {
                        "role": "system",
                        "extra": {"entry": True},
                        "content": (
                            'You write a Python function prologue. Return JSON with old set to "<entry>" '
                            "and new set to the extra Python statements only. Use relative indentation "
                            "from column zero. The tool inserts your statements BEFORE the function "
                            "body and handles outer indentation. Do not repeat the original code."
                        ),
                    }
                    instruction = (
                        "Write a short function entry block. Handle each distinct boundary "
                        "in the bug report before accessing the input. Continue into the "
                        "existing function body for all other inputs."
                    )
                    if scope.generator:
                        instruction += (
                            " This is a generator. Use bare return to stop. An iterable can be "
                            "a one-shot iterator. To check emptiness, peek with next, handle "
                            "StopIteration, and restore the first item lazily with itertools.chain. "
                            "Never rely on its truth value or length."
                        )
                    self.env.entry = True
                    if self.n_calls > 1:
                        instruction += " Correct the rejected prologue using the public failure."
            prompt = (
                f"Original source:\n{source}\nPublic test:\n{task.public}\n"
                f"Rejected attempt:\n{prior}\nPublic feedback:\n{feedback}\n"
                f"Required behavior: {task.issue}\n{instruction}"
            )
            self.messages = [system, {"role": "user", "content": prompt}]
        return super().query()


class ContextualAgent(AdaptiveAgent):
    """Allow a local signature and a bounded docstring beyond the selected lines."""

    def query(self):
        from .helpers import single_helper

        if not (0 < self.n_calls < self.config.step_limit):
            return super().query()
        task = self.env.problem
        helper = single_helper(task)
        if helper is None:
            return super().query()
        source = task.excerpt
        scope = scope_of(task)
        if scope:
            source = scope.signature + "\n" + scope.code
        prompt = (
            f"Original source:\n{source}\nLocal helper:\n{helper.contract}\n"
            f"Public test:\n{task.public}\nPublic feedback:\n{self.messages[-1]['content'][-700:]}\n"
            f"Rejected attempt:\n{self.messages[-2]['content'][:400]}\n"
            f"Required behavior: {task.issue}\n"
            "An omitted argument can cause a mismatch between a helper's default and its "
            "caller's conventions. Change only this call, passing an explicit keyword "
            "argument. Reuse a value that the surrounding code already handles. "
            f"Set old to {json.dumps(helper.call)} and new to the corrected call."
        )
        prompt += helper.feedback(self.messages[-2]["content"])
        self.messages = [self.messages[0], {"role": "user", "content": prompt}]
        return DefaultAgent.query(self)
