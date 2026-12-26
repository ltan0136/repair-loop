import json
import unittest
from dataclasses import replace
from unittest.mock import patch

from test_loop import FAIL, GOOD, PASS, PRIVATE, TASK, Chat, edit

from repairloop.adaptive import apply_edit, scope_of
from repairloop.client import LocalChat
from repairloop.evidence import compare, examples
from repairloop.helpers import single_helper
from repairloop.loop import repair

SOURCE = '''def stream(data, limit):
    """Preserve my docstring."""
    it = iter(data)
    yield from it
'''
STREAM = replace(TASK, files={"module.py": SOURCE}, start=1, end=4)
ENTRY = json.dumps({"old": "<entry>", "new": "if limit < 1:\n    return"})


def simulate(task, replies, checks, **kwargs):
    results = iter(checks)
    return repair(task, Chat(replies), run=lambda *_: next(results), **kwargs)


class AdaptiveTests(unittest.TestCase):
    def test_guard_does_not_move_docstring_or_overwrite_body(self):
        source, operation = apply_edit(STREAM, ENTRY, True)
        self.assertEqual(operation, "entry")
        self.assertEqual(
            source, SOURCE.replace("    it =", "    if limit < 1:\n        return\n    it =")
        )
        self.assertEqual(STREAM.files["module.py"], SOURCE)

    def test_entry_requires_an_unambiguous_in_scope_function(self):
        for task in (
            replace(STREAM, end=2),
            replace(STREAM, start=2),
            replace(STREAM, files={"module.py": SOURCE + "def g(): pass\n"}, end=5),
            replace(STREAM, files={"module.py": "def f(x): return x\n"}, end=1),
            replace(STREAM, files={"module.py": 'def f(x):\n    "doc"; return x\n'}, end=2),
        ):
            with self.assertRaises(ValueError):
                apply_edit(task, ENTRY, True)
        with self.assertRaises(ValueError):
            apply_edit(STREAM, ENTRY, False)
        with self.assertRaises(ValueError):
            apply_edit(STREAM, json.dumps({"old": "yield from it", "new": "pass"}), True)
        with self.assertRaises(ValueError):
            apply_edit(STREAM, json.dumps({"old": "<entry>", "new": None}), True)

    def test_fix_relative_indentation_only_if_syntax_invalid(self):
        source, action = apply_edit(TASK, edit("1\n# note"), False)
        self.assertEqual(action, "literal")
        self.assertIn("return 1\n# note", source)
        raw = json.dumps({"old": "return x", "new": "if x:\n    return x\nreturn 0"})
        source, action = apply_edit(TASK, raw, False)
        self.assertEqual(action, "reindent")
        self.assertIn("    if x:\n        return x\n    return 0", source)

    def test_optional_decisions_identified_by_structure(self):
        code = "def f(p=3, *, scale=None):\n    return scale(p) if scale else p\n"
        task = replace(TASK, start=1, files={"module.py": code})
        self.assertEqual(scope_of(task).decisions, ("return scale(p) if scale else p",))
        other = replace(task, files={"module.py": code.replace("None", "False")})
        self.assertFalse(scope_of(other).decisions)

    def test_matched_first_prompt_guard_retry_and_budget(self):
        args = dict(task=STREAM, budget=2)
        control = simulate(replies=["{}", "{}"], checks=[FAIL], policy="default", **args)
        adaptive = simulate(
            replies=["{}", ENTRY], checks=[FAIL, PASS, PRIVATE, GOOD], policy="adaptive", **args
        )
        self.assertEqual(adaptive["attempts"][1]["operation"], "entry")
        self.assertEqual(compare([control, adaptive])["adaptive_only"], ["issue"])
        self.assertNotIn("hidden", json.dumps(adaptive))

    def test_entry_grammar_enforced_by_local_transport(self):
        with patch("repairloop.client.http.client.HTTPConnection") as connection:
            client = connection.return_value
            response = client.getresponse.return_value
            response.status = 200
            response.read.return_value = b'{"choices":[]}'
            LocalChat("test")([], entry=True)
            body = json.loads(client.request.call_args.args[2])
            props = body["response_format"]["json_schema"]["schema"]["properties"]
            self.assertEqual(props["old"]["enum"], ["<entry>"])


class HelperTests(unittest.TestCase):
    def case(self, expression):
        code = (
            'def build(value, *, suffix=None):\n    """Specify a suffix."""\n'
            "    return private_implementation(value, suffix)\n"
            "def use(x):\n    return " + expression + "\n"
        )
        return replace(TASK, start=4, end=5, files={"module.py": code})

    def test_selects_only_unambiguous_omissions(self):
        helper = single_helper(self.case("build(x)"))
        self.assertEqual(helper.call, "build(x)")
        self.assertIn("suffix=None", helper.contract)
        self.assertIn("Specify a suffix.", helper.contract)
        for call in ("build(x, suffix=2)", "build(*x)", "build(x) + build(0)", "obj.build(x)"):
            self.assertIsNone(single_helper(self.case(call)))

    def test_helper_only_reaches_contextual_retry(self):
        task = self.case("build(x)")
        reply = json.dumps({"old": "build(x)", "new": "build(x, suffix=1)"})
        args = dict(task=task, replies=["{}", reply], checks=[FAIL, PASS, PRIVATE, GOOD], budget=2)
        trial = simulate(policy="contextual", **args)
        self.assertEqual(trial["status"], "accepted")
        self.assertNotIn("Specify a suffix.", json.dumps(trial["calls"][0]))
        self.assertIn("Specify a suffix.", json.dumps(trial["calls"][1]))
        self.assertNotIn("private_implementation", json.dumps(trial["calls"]))
        self.assertNotIn("hidden", json.dumps(trial))

    def test_feedback_uses_declared_constants_and_visible_identity_tests(self):
        code = (
            "def pack(x, flag=0, *, fill=None):\n    return x\n"
            "def use(x):\n    value = pack(x, 3)\n    return value is not EMPTY\n"
            "outside = other is OUTSIDE\n"
        )
        task = replace(TASK, files={"module.py": code}, start=3, end=5)
        helper = single_helper(task)
        self.assertEqual(helper.defaults, (("fill", "None"),))
        self.assertEqual(helper.identity_names, ("EMPTY",))
        for wrong in ("{}", "null", "bad json", '["bad"]'):
            self.assertEqual(helper.feedback(wrong), "")
        repeated = json.dumps({"old": "pack(x, 3)", "new": "pack(x, 3, fill=None)"})
        self.assertIn("repeats the declared default", helper.feedback(repeated))
        self.assertIn("EMPTY", helper.feedback(repeated))
        self.assertEqual(helper.feedback(repeated.replace("None", "EMPTY")), "")
        self.assertEqual(helper.feedback(repeated.replace("fill=None", "flag=0")), "")

    def test_feedback_after_a_redundant_edit_only(self):
        task = self.case("build(x)")
        bad = json.dumps({"old": "build(x)", "new": "build(x, suffix=None)"})
        good = bad.replace("None", "7")
        trial = simulate(
            task, ["{}", bad, good], [FAIL, FAIL, PASS, PRIVATE, GOOD], policy="contextual"
        )
        self.assertEqual(trial["status"], "accepted")
        self.assertNotIn("repeats the declared default", json.dumps(trial["calls"][:2]))
        self.assertIn("repeats the declared default", json.dumps(trial["calls"][2]))

    def test_no_matching_helper_uses_the_adaptive_retry(self):
        args = dict(
            task=STREAM, replies=["{}", ENTRY], checks=[FAIL, PASS, PRIVATE, GOOD], budget=2
        )
        a = simulate(policy="adaptive", **args)
        b = simulate(policy="contextual", **args)
        self.assertEqual(a["calls"], b["calls"])
        self.assertEqual(a["attempts"], b["attempts"])


class AuditTests(unittest.TestCase):
    def test_false_pass_rejected_without_new_attempt_or_training_row(self):
        trace = simulate(
            TASK,
            [edit("4")],
            [FAIL, PASS, PRIVATE, GOOD, PRIVATE, PRIVATE],
            policy="adaptive",
            audit="hidden audit",
        )
        self.assertEqual(trace["status"], "rejected")
        self.assertEqual(len(trace["calls"]), 1)
        self.assertNotIn("patch", trace)
        self.assertNotIn("hidden", json.dumps(trace))
        self.assertEqual(examples([{**trace, "model": "live"}]), [])

    def test_unequal_audit_gates_do_not_compare(self):
        a = simulate(TASK, [edit("4")], [FAIL, PASS, PRIVATE, GOOD], policy="default")
        b = simulate(TASK, [edit("4")], [FAIL, PASS, PRIVATE, GOOD, PRIVATE, GOOD], audit="other")
        with self.assertRaises(ValueError):
            compare([a, b])
        del b["audit_candidate"]
        with self.assertRaises(ValueError):
            examples([{**b, "model": "live"}])
