import hashlib
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from repairloop.cli import main
from repairloop.problem import Problem
from repairloop.release import verify_release
from repairloop.sandbox import Check
from scripts.release_example import FILES, generate

FAIL = Check("fail", ("private_case",), "private_failure_detail")
PASS = Check("pass", ("private_case",))


def replay(files, suite):
    if "discounted(subtotal" in suite:
        return PASS if "+ 5" in files["promotions.py"] else FAIL
    key = "pricing.py" if "from pricing" in suite else "promotions.py"
    return FAIL if files[key] == FILES[key] else PASS


class ReleaseTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)
        generate(self.base / "input")
        self.root = self.base / "input" / "bundle"
        self.correct = self.base / "input" / "corrected"
        self.conflict = self.base / "input" / "conflict"

    def test_release_requires_every_team_and_whole_system(self):
        blocked = verify_release(self.root, self.conflict, run=replay)
        self.assertEqual([row["status"] for row in blocked["components"]], ["ready", "ready"])
        self.assertEqual(blocked["status"], "conflict")
        self.assertEqual(blocked["combined"][-1]["verdict"], "fail")
        self.assertNotIn("patch", blocked)
        self.assertNotIn("private_", json.dumps(blocked))
        good = verify_release(self.root, self.correct, run=replay)
        self.assertEqual(good["status"], "ready_for_review")
        self.assertEqual(len(good["combined"]), 5)
        self.assertEqual(good["patch_sha256"], hashlib.sha256(good["patch"].encode()).hexdigest())
        for file, original in FILES.items():
            self.assertIn(f"+++ b/{file}", good["patch"])
            self.assertEqual((self.root / "price" / "src" / file).read_text(), original)

    def test_missing_or_rejected_work_never_produces_partial_patch(self):
        partial = self.base / "partial"
        partial.mkdir()
        (partial / "price").mkdir()
        record = (self.correct / "price" / "edit.json").read_bytes()
        (partial / "price" / "edit.json").write_bytes(record)
        report = verify_release(self.root, partial, run=replay)
        self.assertEqual(report["status"], "missing")
        self.assertEqual(report["components"][1]["owner"], "Promotions")
        self.assertEqual(report["combined"], [])
        self.assertNotIn("patch", report)
        refused = verify_release(self.root, self.correct, run=lambda *_: FAIL)
        self.assertEqual(refused["status"], "rejected")
        self.assertNotIn("patch", refused)

    def test_test_set_drift_or_unavailable_evidence_blocks_release(self):
        for invalid in (Check("timeout"), Check("pass", ("changed",)), Check("pass")):

            def drift(files, suite, bad=invalid):
                if "+ 5" in files["promotions.py"] and "discounted(subtotal" in suite:
                    return bad
                return replay(files, suite)

            result = verify_release(self.root, self.correct, run=drift)
            self.assertEqual(result["status"], "invalid")
            self.assertNotIn("patch", result)
        self.assertEqual(
            verify_release(self.root, self.correct, run=lambda *_: PASS)["status"], "invalid"
        )

    def test_final_rerun_detects_cross_component_regression(self):
        def crossing(files, suite):
            if "+ 5" in files["promotions.py"] and "subtotal(3)" in suite:
                return FAIL
            return replay(files, suite)

        report = verify_release(self.root, self.correct, run=crossing)
        self.assertEqual(report["status"], "conflict")
        self.assertEqual(report["combined"][1]["verdict"], "fail")
        self.assertEqual(report["combined"][-1]["verdict"], "pass")
        self.assertNotIn("patch", report)

    def test_accepted_local_trace_is_reconstructed_and_rechecked(self):
        mixed = self.base / "mixed"
        task = Problem.load(self.root / "price")
        edit = {"old": "100 * units", "new": "125 * units"}
        source = task.apply(json.dumps(edit))
        digest = hashlib.sha256(source.encode()).hexdigest()
        trace = {
            "status": "accepted",
            "case_sha256": task.fingerprint,
            "policy": "recover",
            "base": task.base,
            "split": task.split,
            "id": task.id,
            "calls": [{"reply": json.dumps(edit)}],
            "attempts": [{"sha256": digest}],
        }
        for key in ("price", "discount"):
            (mixed / key).mkdir(parents=True)
        (mixed / "discount" / "edit.json").write_bytes(
            (self.correct / "discount" / "edit.json").read_bytes()
        )
        proposal = mixed / "price" / "trace.json"
        proposal.write_text(json.dumps(trace))
        self.assertEqual(verify_release(self.root, mixed, run=replay)["status"], "ready_for_review")
        self.assertEqual(
            verify_release(self.root, mixed, run=lambda *_: FAIL)["status"], "rejected"
        )
        audit = (self.root / "price" / "accept.py").read_bytes()
        trace["audit_sha256"] = hashlib.sha256(audit).hexdigest()
        proposal.write_text(json.dumps(trace))
        with self.assertRaisesRegex(ValueError, "audit"):
            verify_release(self.root, mixed, run=replay)
        (self.root / "price" / "audit.py").write_bytes(audit)
        result = verify_release(self.root, mixed, run=replay)
        self.assertIn("audit", result["components"][0]["checks"])
        self.assertEqual(len(result["combined"]), 6)
        trace["attempts"][0]["sha256"] = "stale"
        proposal.write_text(json.dumps(trace))
        with self.assertRaisesRegex(ValueError, "digest"):
            verify_release(self.root, mixed, run=replay)

    def test_mismatched_base_and_overlapping_target_rejected_before_execution(self):
        path = self.root / "discount" / "task.json"
        original = json.loads(path.read_bytes())
        for change in ({"base": "different"}, {"split": "dev"}, {"target": "pricing.py"}):
            path.write_text(json.dumps({**original, **change}))
            with self.assertRaises(ValueError):
                verify_release(self.root, self.correct, run=lambda *_: self.fail("ran"))
        path.write_text(json.dumps(original))
        (self.root / "discount" / "src" / "pricing.py").write_bytes(b"x=1\n")
        with self.assertRaisesRegex(ValueError, "snapshot"):
            verify_release(self.root, self.correct, run=replay)

    def test_changed_checks_and_ambiguous_manifest_are_refused(self):
        path = self.root / "price" / "accept.py"
        path.write_bytes(path.read_bytes() + b"\n")
        with self.assertRaisesRegex(ValueError, "Stale"):
            verify_release(self.root, self.correct, run=replay)
        manifest = self.root / "release.json"
        manifest.write_text('{"id":"one","id":"two","components":[]}')
        with self.assertRaisesRegex(ValueError, "Repeated"):
            verify_release(self.root, self.correct, run=replay)

    def command(self, source, out):
        return ["release", str(self.root), "--submissions", str(source), "--out", str(out)]

    def test_existing_output_and_nested_output_are_refused(self):
        with patch("repairloop.release.verify_release") as execute:
            for folder in (self.base, self.root / "output", self.correct / "out"):
                self.assertEqual(main(self.command(self.correct, folder)), 2)
            execute.assert_not_called()

    @unittest.skipUnless(sys.platform == "linux", "Requires Linux namespaces")
    def test_real_sandbox_handoff(self):
        rejected, ready = self.base / "rejected", self.base / "ready"
        self.assertEqual(main(self.command(self.conflict, rejected)), 1)
        self.assertFalse((rejected / "release.patch").exists())
        self.assertEqual(json.loads((rejected / "release.json").read_bytes())["status"], "conflict")
        self.assertEqual(main(self.command(self.correct, ready)), 0)
        self.assertTrue((ready / "release.patch").is_file())
        self.assertEqual((ready / "release.patch").read_text().count("+++ b/"), 2)
