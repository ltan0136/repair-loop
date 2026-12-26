import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from repairloop.cli import main
from repairloop.problem import Problem
from repairloop.sandbox import run_check

PUBLIC = """
import unittest
from module import twice

class Checks(unittest.TestCase):
    def test_public(self):
        self.assertEqual(twice(2), 4)
"""

PRIVATE = """
import unittest
from module import twice

class Checks(unittest.TestCase):
    def test_private_edge(self):
        self.assertEqual(twice(-3), -6)
"""

FILES = {"module.py": "def twice(x):\n    return x\n"}


def fixture(case: Path):
    src = case / "src"
    src.mkdir(parents=True)
    (src / "module.py").write_text(FILES["module.py"])
    (case / "public.py").write_text(PUBLIC)
    (case / "accept.py").write_text(PRIVATE)
    task = {
        "id": "integration",
        "issue": "Double numbers",
        "base": "abc",
        "target": "module.py",
        "start": 1,
        "end": 2,
        "split": "test",
    }
    (case / "task.json").write_text(json.dumps(task))


class CaseTests(unittest.TestCase):
    def test_rejects_symlinks_and_unrelated_files(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            fixture(root)
            path = root / "src/alias.py"
            path.symlink_to(root / "accept.py")
            with self.assertRaises(ValueError):
                Problem.load(root)
            path.unlink()
            (root / "src/.env").touch()
            with self.assertRaises(ValueError):
                Problem.load(root)

    def test_rejects_traversal(self):
        with self.assertRaises(ValueError):
            run_check({"../outside.py": "pass"}, PUBLIC)


@unittest.skipUnless(sys.platform == "linux", "Requires Linux namespaces")
class SandboxTests(unittest.TestCase):
    def test_isolation(self):
        checks = """
import os
import pathlib
import unittest

class Checks(unittest.TestCase):
    def test_isolated(self):
        self.assertNotIn('PRIVATE_MARKER', os.environ)
        self.assertFalse(pathlib.Path('/accept.py').exists())
        self.assertEqual(os.listdir('/src'), ['module.py'])
        names = [r.split(':', 1)[0].strip() for r in pathlib.Path('/proc/net/dev').read_text().splitlines()[2:]]
        self.assertEqual(names, ['lo'])
        with self.assertRaises(OSError):
            pathlib.Path('/src/other').write_text('unexpected')
"""
        with patch.dict(os.environ, PRIVATE_MARKER="private"):
            result = run_check(FILES, checks)
        self.assertEqual(result.status, "pass", result.detail)

    def test_no_tests_skip_or_early_exit_never_pass(self):
        for source in [
            "from unittest import TestCase as Checks",
            PUBLIC.replace("def test_public", "@unittest.skip('skip')\n    def test_public"),
            "import os\nos._exit(0)",
            "print('OK')",
        ]:
            self.assertEqual(run_check(FILES, source).status, "incomplete")

    def test_timeout(self):
        self.assertEqual(run_check(FILES, "while True: pass", timeout=0.5).status, "timeout")

    def run_case(self, replacements, expected):
        def reply(client, messages):
            self.assertNotIn("test_private_edge", json.dumps(messages))
            edit = {"old": "return x", "new": "return " + next(replacements)}
            return {"choices": [{"message": {"content": json.dumps(edit)}}]}

        with (
            tempfile.TemporaryDirectory() as tmp,
            patch("repairloop.cli.LocalChat.__call__", reply),
        ):
            case = Path(tmp) / "task"
            out = Path(tmp) / "result"
            fixture(case)
            args = ["run", str(case), "--out", str(out), "--model", "replay"]
            code = main(args)
            trace = json.loads((out / "trace.json").read_bytes())
            self.assertEqual(trace["status"], expected)
            self.assertEqual(code, 0 if expected == "accepted" else 1)
            self.assertEqual((out / "accepted.patch").exists(), expected == "accepted")
            self.assertNotIn("test_private_edge", json.dumps(trace))
            self.assertEqual((case / "src/module.py").read_text(), FILES["module.py"])
            return trace

    def test_real_execution_and_repair(self):
        trace = self.run_case(iter(["x + 1", "2*x"]), "accepted")
        self.assertEqual([a["status"] for a in trace["attempts"]], ["fail", "pass"])

    def test_overfit_reproducing_case(self):
        trace = self.run_case(iter(["4"]), "rejected")
        self.assertEqual(len(trace["calls"]), 1)

    def test_extra_audit_stops_patch_and_never_reaches_the_model(self):
        with tempfile.TemporaryDirectory() as tmp:
            case = Path(tmp) / "task"
            out = Path(tmp) / "result"
            audit = Path(tmp) / "extra.py"
            fixture(case)
            audit.write_text(
                PRIVATE.replace("test_private_edge", "test_audit")
                .replace("-3", "5")
                .replace("-6", "10")
            )
            edit = {"old": "return x", "new": "return 4 if x == 2 else -6"}
            reply = {"choices": [{"message": {"content": json.dumps(edit)}}]}
            with patch("repairloop.cli.LocalChat.__call__", return_value=reply) as request:
                result = main(
                    [
                        "run",
                        str(case),
                        "--out",
                        str(out),
                        "--audit",
                        str(audit),
                        "--policy",
                        "contextual",
                        "--model",
                        "replay",
                    ]
                )
            request.assert_called_once()
            self.assertEqual(result, 1)
            self.assertFalse((out / "accepted.patch").exists())
            trace = json.loads((out / "trace.json").read_bytes())
            self.assertEqual(trace["accept_candidate"]["status"], "pass")
            self.assertEqual(trace["audit_candidate"]["status"], "fail")
            self.assertEqual(trace["status"], "rejected")
            self.assertNotIn("test_audit", json.dumps(trace))
