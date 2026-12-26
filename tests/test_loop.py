import json
import unittest
from dataclasses import replace

from repairloop.evidence import compare, examples
from repairloop.loop import repair
from repairloop.problem import Problem
from repairloop.sandbox import Check

TASK = Problem(
    "issue",
    "abc",
    "train",
    "Double the input",
    "module.py",
    2,
    2,
    {"module.py": "def twice(x):\n    return x\n"},
    "public",
    "hidden question",
)
FAIL = Check("fail", ("test",), "wrong answer")
PASS = Check("pass", ("test",))
PRIVATE = Check("fail", ("hidden name",), "hidden detail")
GOOD = Check("pass", ("hidden name",))


def edit(line):
    return json.dumps({"old": "return x", "new": "return " + line})


class Chat:
    def __init__(self, replies):
        self.replies = iter(replies)

    def __call__(self, messages):
        return {"choices": [{"message": {"content": next(self.replies)}}]}


def simulate(replies, checks, policy="recover", budget=3):
    results = iter(checks)
    return repair(
        TASK, Chat(replies), policy=policy, budget=budget, run=lambda files, suite: next(results)
    )


class LoopTests(unittest.TestCase):
    def test_recovers_without_private_feedback(self):
        trace = simulate([edit("4"), edit("4"), edit("2*x")], [FAIL, FAIL, PASS, PRIVATE, GOOD])
        self.assertEqual(trace["status"], "accepted")
        self.assertEqual([a["status"] for a in trace["attempts"]], ["fail", "duplicate", "pass"])
        self.assertIn("+    return 2*x", trace["patch"])
        self.assertNotIn("hidden", json.dumps(trace))
        self.assertIn("wrong answer", trace["calls"][1]["messages"][-1]["content"])
        self.assertEqual(len(trace["calls"][-1]["messages"]), 2)
        self.assertEqual(TASK.files["module.py"], "def twice(x):\n    return x\n")

    def test_retry_focuses_on_original_statements(self):
        result = simulate([edit("5"), edit("2*x")], [FAIL, FAIL, PASS, PRIVATE, GOOD])
        retry = result["calls"][1]["messages"][-1]["content"]
        self.assertIn("Candidate statements from the original source:\nreturn x", retry)
        self.assertNotIn("return 5", retry)

    def test_suggestions_are_unique_and_in_scope(self):
        task = replace(
            TASK,
            start=2,
            end=7,
            issue="Inspect delta",
            files={
                "module.py": "def f(x):\n    'doc'\n    a = 1\n    a = 1\n    b = 2\n    delta = x\n    c = 3\n    return x\n"
            },
        )
        self.assertEqual(task.suggested_lines(), ["b = 2", "delta = x", "c = 3"])

    def test_syntax_error_yields_no_suggestions(self):
        problem = replace(TASK, files={"module.py": "def invalid(:\npass\n"})
        self.assertEqual(problem.suggested_lines(), [])

    def test_no_retry_after_judgment(self):
        result = simulate([edit("4")], [FAIL, PASS, PRIVATE, PRIVATE])
        self.assertEqual(result["status"], "rejected")
        self.assertNotIn("patch", result)
        self.assertNotIn("hidden", json.dumps(result))

    def test_no_vacuous_acceptance(self):
        for checks in (
            [FAIL, PASS, GOOD],
            [FAIL, PASS, PRIVATE, PASS],
            [FAIL, PASS, PRIVATE, Check("timeout")],
        ):
            result = simulate([edit("4")], checks)
            self.assertEqual(result["status"], "acceptance_invalid")
            self.assertNotIn("patch", result)

    def test_failed_or_green_preflight_never_calls_model(self):
        for check in (Check("incomplete"), Check("timeout"), PASS):
            result = simulate([], [check])
            self.assertFalse(result["calls"])
            self.assertNotIn("patch", result)

    def test_malformed_attempts_count_towards_budget(self):
        result = simulate(["oops", edit("x")], [FAIL], budget=2)
        self.assertEqual(result["status"], "exhausted")
        self.assertEqual([a["status"] for a in result["attempts"]], ["invalid", "invalid"])

    def test_changed_public_test_set_abstains(self):
        result = simulate([edit("2*x")], [FAIL, GOOD])
        self.assertEqual(result["status"], "invalid_public_suite")

    def test_invalid_scope_is_rejected(self):
        for change in (
            {"old": ""},
            {"old": "def twice"},
            {"old": 1},
            {"new": "a\0b"},
            {"path": "../other"},
            {"new": None},
            {"new": "a\rb"},
        ):
            with self.assertRaises(ValueError):
                TASK.apply(json.dumps({**json.loads(edit("1")), **change}))

    def test_ambiguous_edit_rejected(self):
        task = replace(TASK, start=1)
        with self.assertRaises(ValueError):
            task.apply(json.dumps({"old": "x", "new": "z"}))

    def test_multiline_fix_keeps_text_outside_scope(self):
        new = "result = 2*x\n    return result"
        source = TASK.apply(json.dumps({"old": "return x", "new": new}))
        self.assertEqual(source, "def twice(x):\n    " + new + "\n")


class EvidenceTests(unittest.TestCase):
    def setUp(self):
        self.a = simulate([edit("4"), edit("5")], [FAIL, FAIL, FAIL], policy="default", budget=2)
        self.b = simulate([edit("4"), edit("2*x")], [FAIL, FAIL, PASS, PRIVATE, GOOD], budget=2)

    def test_matched_pair_includes_all_spend(self):
        self.assertEqual(len(self.a["calls"][-1]["messages"]), 4)
        result = compare([self.a, self.b])
        self.assertEqual(result["recover_only"], ["issue"])
        self.assertEqual(result["default"]["calls"], 2)
        self.assertIsNone(result["recover"]["input_tokens"])

    def test_unmatched_trials_rejected(self):
        for traces in ([self.a], [self.a, {**self.b, "seed": 23}], [self.b, self.b]):
            with self.assertRaises(ValueError):
                compare(traces)

    def test_training_gate_and_deduplication(self):
        accepted = {**self.b, "model": "teacher"}
        self.assertFalse(
            examples([self.a, self.b, {**accepted, "split": "test"}, {**accepted, "split": "dev"}])
        )
        rows = examples([accepted, accepted])
        self.assertEqual(len(rows), 1)
        self.assertNotIn("hidden", json.dumps(rows))
        self.assertEqual(rows[0]["completion"], [{"role": "assistant", "content": edit("2*x")}])
        with self.assertRaises(ValueError):
            examples([{**accepted, "accept_candidate": {"count": 0, "status": "pass"}}])
