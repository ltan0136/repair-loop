"""Preserve the implementation on retries and reject obvious public-example shortcuts."""

import ast

from minisweagent.agents.default import DefaultAgent

from .adaptive import scope_of
from .helpers import single_helper
from .problem import Problem


def _specific(node):
    if isinstance(node, (ast.List, ast.Tuple, ast.Set)):
        return bool(node.elts) and all(isinstance(x, ast.Constant) for x in node.elts)
    if not isinstance(node, ast.Constant):
        return False
    value = node.value
    return (isinstance(value, (str, bytes)) and len(value) > 1) or (
        type(value) in (int, float) and abs(value) > 2
    )


def copies_example(problem: Problem, candidate: str) -> bool:
    """A heuristic using public data only. Never run or evaluate the expressions."""
    try:
        tests = ast.parse(problem.public)
        literals = {ast.dump(n) for n in ast.walk(tests) if _specific(n)}
        if not literals:
            return False
        original = ast.parse(problem.files[problem.target])
        literals.difference_update(ast.dump(n) for n in ast.walk(original) if _specific(n))
        for node in ast.walk(ast.parse(candidate)):
            if isinstance(node, ast.Compare) and any(
                isinstance(op, (ast.Eq, ast.NotEq)) for op in node.ops
            ):
                if any(ast.dump(x) in literals for x in (node.left, *node.comparators)):
                    return True
            if isinstance(node, (ast.Return, ast.Yield)) and node.value is not None:
                if ast.dump(node.value) in literals:
                    return True
    except (ValueError, RecursionError, SyntaxError):
        return False
    return False


def guidance(task, prior):
    scope = scope_of(task)
    helper = single_helper(task)
    advice = []
    if scope and scope.decisions:
        advice.append(
            "Check omission versus false-valued optional parameters on: "
            + " ".join(scope.decisions)
        )
    if helper:
        advice.append(
            f"Local helper {helper.contract}\nCheck whether the default at {helper.call} "
            "agrees with the caller." + helper.feedback(prior)
        )
    if scope and scope.generator:
        advice.append(
            "Preserve one-shot, lazy consumption. If validation is required, place it before the first read."
        )
    return "\n".join(advice)


class GroundedAgent(DefaultAgent):
    """Keep the same first prompt and allow an interior edit on every retry."""

    def query(self):
        if 0 < self.n_calls < self.config.step_limit:
            task = self.env.problem
            prior = self.messages[-2]["content"]
            observation = self.messages[-1]["content"][-760:]
            if self.env.attempts[-1]["status"] == "invalid":
                next_step = "Copy a unique original expression or whole line verbatim for old."
            else:
                next_step = (
                    "Trace how the incorrect value is produced and consumed. Edit the faulty "
                    "expression, state update, or return. For missing logic replace one line "
                    "with that line and the missing statement at the right indentation."
                )
            prompt = (
                f"Issue: {task.issue}\nOriginal editable code:\n{task.excerpt}\n"
                f"Public check:\n{task.public}\nPrevious edit:\n{prior[:520]}\n"
                f"Public result:\n{observation}\n{guidance(task, prior)}\n"
                f"{next_step} Fix the rule for all valid inputs. Do not special-case "
                "example constants or hide errors with a fallback. Preserve unrelated behavior. "
                "Return one exact old/new replacement in the original source."
            )
            self.messages = [self.messages[0], {"role": "user", "content": prompt}]
        return super().query()
