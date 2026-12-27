"""Write a synthetic two-team handoff with successful and incompatible edits."""

import argparse
import json
from pathlib import Path

from repairloop.problem import Problem

FILES = {
    "pricing.py": "def subtotal(units):\n    return 100 * units\n",
    "promotions.py": "def discounted(cents):\n    return cents\n",
}


def _write(path, content):
    if isinstance(content, dict):
        content = json.dumps(content, indent=2) + "\n"
    with path.open("x", encoding="utf-8", newline="\n") as stream:
        stream.write(content)


def suite(imports, expression, expected):
    return f"""import unittest
{imports}

class Checks(unittest.TestCase):
    def test_amount(self):
        self.assertEqual({expression}, {expected})
"""


def generate(folder: Path):
    folder.mkdir(parents=True)
    root = folder / "bundle"
    root.mkdir()
    entries = [{"case": "price", "owner": "Catalog"}, {"case": "discount", "owner": "Promotions"}]
    _write(root / "release.json", {"id": "checkout-1", "components": entries})
    imports = "from pricing import subtotal\nfrom promotions import discounted"
    _write(root / "integration.py", suite(imports, "discounted(subtotal(1))", 113))
    for name in ("conflict", "corrected"):
        (folder / name).mkdir()
    for key, target, issue, public, private, old, new in [
        (
            "price",
            "pricing.py",
            "Use a unit price of 125 cents.",
            suite("from pricing import subtotal", "subtotal(2)", 250),
            suite("from pricing import subtotal", "subtotal(3)", 375),
            "100 * units",
            "125 * units",
        ),
        (
            "discount",
            "promotions.py",
            "Take ten percent off and round half cents up.",
            suite("from promotions import discounted", "discounted(100)", 90),
            suite("from promotions import discounted", "discounted(200)", 180),
            "return cents",
            "return cents * 9 // 10",
        ),
    ]:
        case = root / key
        (case / "src").mkdir(parents=True)
        for path, source in FILES.items():
            _write(case / "src" / path, source)
        _write(
            case / "task.json",
            {
                "id": key,
                "base": "checkout-v1",
                "split": "test",
                "issue": issue,
                "target": target,
                "start": 1,
                "end": 2,
            },
        )
        _write(case / "public.py", public)
        _write(case / "accept.py", private)
        fingerprint = Problem.load(case).fingerprint
        for name in ("conflict", "corrected"):
            change = new
            if key == "discount" and name == "corrected":
                change = "return (cents * 9 + 5) // 10"
            (folder / name / key).mkdir()
            _write(
                folder / name / key / "edit.json",
                {"case_sha256": fingerprint, "old": old, "new": change},
            )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    generate(parser.parse_args().folder)
