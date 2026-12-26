import hashlib
import json
import shutil
import unittest
from dataclasses import replace
from pathlib import Path
from unittest.mock import patch

from test_loop import FAIL, GOOD, PASS, PRIVATE, TASK, Chat, edit

from repairloop.evidence import compare
from repairloop.formatting import format_changes
from repairloop.grounded import copies_example
from repairloop.job import Job, Stage, localize, run_job
from repairloop.loop import repair
from repairloop.projection import original_patch
from repairloop.sandbox import command
from scripts.adapter_ab import align, summarize
from scripts.replay_job import compact, replay
from scripts.train_lora import brief
from scripts.verified_training import diff_edit
from scripts.verified_training import tests_for as select_tests


class RetryTests(unittest.TestCase):
    def test_same_reference_action_after_invalid_first_attempt(self):
        task = replace(TASK, start=1)

        def simulate(policy):
            checks = iter([FAIL, PASS, PRIVATE, GOOD])
            return repair(
                task,
                Chat(["{}", edit("2*x")]),
                policy=policy,
                budget=2,
                run=lambda *_: next(checks),
            )

        old = simulate("contextual")
        current = simulate("grounded")
        self.assertEqual(old["status"], "exhausted")
        self.assertEqual(current["status"], "accepted")
        self.assertEqual(old["calls"][0], current["calls"][0])
        self.assertIn(task.excerpt, current["calls"][1]["messages"][1]["content"])
        self.assertNotIn("hidden", json.dumps(current))

    def test_obvious_example_copy_cannot_end_search(self):
        task = replace(TASK, public="assert twice(41) == 82")
        checks = iter([FAIL, PASS, PASS, PRIVATE, GOOD])
        trace = repair(
            task,
            Chat([edit("82"), edit("2*x")]),
            policy="grounded",
            budget=2,
            run=lambda *_: next(checks),
        )
        self.assertEqual([a["status"] for a in trace["attempts"]], ["shortcut", "pass"])
        self.assertIn("2*x", trace["patch"])
        self.assertTrue(copies_example(task, "if x == 41: pass"))
        self.assertFalse(copies_example(task, "if x == 0: pass"))
        self.assertFalse(copies_example(replace(task, public="unparseable("), "return 82"))

    def test_mismatched_generation_limits_do_not_compare(self):
        def trial(policy, cap):
            trace = repair(TASK, Chat(["{}"]), policy=policy, budget=1, run=lambda *_: FAIL)
            return {**trace, "max_tokens": cap}

        with self.assertRaisesRegex(ValueError, "output budget"):
            compare([trial("default", 128), trial("grounded", 480)])


class DatasetTests(unittest.TestCase):
    def test_indel_and_repeated_anchor(self):
        a = "def f(x):\n    x += 1\n    x += 1\n    return x\n"
        b = a.replace("    return x", "    x *= 2\n    return x")
        for src, dst in ((a, b), (b, a), (a, a.replace("1", "3", 1))):
            action = json.loads(diff_edit(src, dst))
            self.assertEqual(src.count(action["old"]), 1)
            self.assertEqual(src.replace(action["old"], action["new"]), dst)
        with self.assertRaises(ValueError):
            diff_edit(a, a)

    def test_unique_literals_only(self):
        row = {
            "entry_point": "f",
            "example_test": "assert f([1]) == 1",
            "test": "assert f([1]) == 1\nassert f(a) == 2\nassert f(3) == 3\nassert f(4)==f(4)",
        }
        self.assertEqual(select_tests(row), ["assert f([1]) == 1", "assert f(3) == 3"])

    def test_brief_keeps_target_and_source(self):
        record = {
            "prompt": [
                {"role": "system"},
                {"role": "user", "content": TASK.prompt("noisy traceback")},
            ],
            "completion": [{"role": "assistant", "content": "target"}],
        }
        short = brief(record)
        self.assertEqual(short["completion"], record["completion"])
        self.assertIn(TASK.excerpt, short["prompt"][1]["content"])
        self.assertNotIn("noisy traceback", json.dumps(short))
        self.assertIn("noisy traceback", json.dumps(record))

    def test_restore_class_indentation_and_refuse_stale_source(self):
        original = b"class C:\n    def twice(x):\n        return x\n"
        problem = replace(
            TASK, files={"module.py": "import math\n" + TASK.files["module.py"]}, start=2, end=3
        )
        args = dict(path="pkg/file.py", digest=hashlib.sha256(original).hexdigest(), lines=(2, 3))
        candidate = problem.apply(edit("2*x"))
        patch = original_patch(problem, candidate, original, **args)
        self.assertIn("+++ b/pkg/file.py", patch)
        self.assertIn("+        return 2*x", patch)
        self.assertNotIn("math", patch)
        with self.assertRaises(ValueError):
            original_patch(problem, candidate, original + b"\n", **args)
        with self.assertRaises(ValueError):
            original_patch(problem, candidate.replace("math", "sys"), original, **args)


def checks(body):
    return (
        "import unittest\nfrom util import first,last\nclass Checks(unittest.TestCase):\n"
        "    def test_value(self):\n        " + body.replace("\n", "\n        ") + "\n"
    )


def endpoint(name, expected):
    reproduce = f"self.assertIsNone({name}([]))"
    return Stage(
        "Return None for an empty sequence",
        checks(reproduce),
        checks(reproduce + f"\nself.assertEqual({name}([3,4]),{expected})"),
    )


JOB = Job(
    "endpoints",
    "base",
    "util.py",
    {"util.py": "def first(xs):\n    return xs[0]\n\ndef last(xs):\n    return xs[-1]\n"},
    (endpoint("first", 3), endpoint("last", 4)),
    checks(
        "self.assertIsNone(first([]))\nself.assertIsNone(last([]))\nself.assertEqual(last([77]),77)"
    ),
)


def action(old, new):
    return json.dumps({"old": old, "new": new})


class JobTests(unittest.TestCase):
    def test_localization_is_bounded_by_target(self):
        src = JOB.files["util.py"]
        self.assertIsNone(localize(src, "util.py", 'File "/src/utilXpy", line 5'))
        self.assertEqual(localize(src, "util.py", 'File "/src/util.py", line 5'), (4, 5))
        self.assertIsNone(localize(src, "util.py", 'File "/src/util.py", line 3'))

    def run_pair(self, last):
        return run_job(
            JOB, Chat([action("xs[0]", "xs[0] if xs else None"), action("xs[-1]", last)])
        )

    def test_only_release_combined_change(self):
        result = self.run_pair("xs[-1] if xs else None")
        self.assertEqual(result["status"], "accepted")
        self.assertEqual(result["patch"].count("else None"), 2)
        self.assertNotIn("77", json.dumps([s["calls"] for s in result["stages"]]))
        self.assertFalse(any("patch" in s for s in result["stages"]))
        self.assertNotIn("else None", JOB.files["util.py"])

    def test_late_failure_withholds_all_edits_and_never_retries(self):
        result = self.run_pair("xs[-1] if len(xs)>1 else None")
        self.assertEqual(result["status"], "rejected")
        self.assertEqual([s["status"] for s in result["stages"]], ["accepted", "accepted"])
        self.assertNotIn("patch", result)

    def test_first_hidden_failure_stops_before_second_stage(self):
        result = run_job(JOB, Chat([action("xs[0]", "None")]))
        self.assertEqual(result["status"], "rejected")
        self.assertEqual(len(result["stages"]), 1)
        self.assertNotIn("patch", result)


class ComparisonTests(unittest.TestCase):
    def test_require_all_four_cells_and_training_separation(self):
        def pair(model):
            result = []
            for policy in ("default", "grounded"):
                trace = repair(
                    replace(TASK, split="test"),
                    Chat(["{}"]),
                    policy=policy,
                    budget=1,
                    run=lambda *_: FAIL,
                    audit="secret",
                )
                result.append({**trace, "model": model, "max_tokens": 128})
            return result

        base, tuned = pair("base"), pair("adapter")
        records = [{"split": "train", "id": "t", "case_sha256": "f", "base": "training_revision"}]
        metrics = {"reload_match": True, "task_ids": ["t"]}
        self.assertEqual(len(summarize(align(base, tuned, records, metrics))), 4)
        with self.assertRaises(ValueError):
            align(base, tuned[:1], records, metrics)
        with self.assertRaises(ValueError):
            align(base, tuned, [{**records[0], "base": TASK.base}], metrics)
        with self.assertRaises(ValueError):
            align(base, [{**t, "max_tokens": 129} for t in tuned], records, metrics)

    def test_recorded_job_is_bound_to_inputs_and_combined_diff(self):
        result = run_job(
            JOB,
            Chat(
                [
                    action("xs[0]", "xs[0] if xs else None"),
                    action("xs[-1]", "xs[-1] if xs else None"),
                ]
            ),
        )
        digest = hashlib.sha256(result["patch"].encode()).hexdigest()
        record = {"summary": compact(result), "patch_sha256": digest}
        self.assertEqual(replay(JOB, record)["patch_sha256"], digest)
        with self.assertRaises(ValueError):
            replay(replace(JOB, integration=JOB.integration + "\n"), record)


class FormatterTests(unittest.TestCase):
    @unittest.skipUnless(shutil.which("ruff"), "requires a local Ruff binary")
    def test_ruff_restricted_to_modified_lines(self):
        src = "x=2\ny=0\n"
        tool = Path(shutil.which("ruff"))
        self.assertEqual(format_changes(src, "x=2\ny=1\n", tool), "x=2\ny = 1\n")

    def test_formatting_must_not_change_syntax_or_other_lines(self):
        for text in ("x=2\ny = 9\n", "x = 2\ny = 1\n"):
            with (
                patch("repairloop.formatting._format", return_value=text),
                self.assertRaises(ValueError),
            ):
                format_changes("x=2\ny=0\n", "x=2\ny=1\n", Path("/trusted/ruff"))

    def test_untrusted_runtime_root_rejected(self):
        with self.assertRaises((ValueError, OSError)):
            command(Path("/tmp/job"), python_root=Path("/"))
