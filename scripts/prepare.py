"""Recreate a pre-fix source tree and two separate check suites for each issue."""

import argparse
import hashlib
import json
import tarfile
import urllib.request
from pathlib import Path

FIXTURES = Path(__file__).parent / "fixtures"
FILES = ("more_itertools/__init__.py", "more_itertools/more.py", "more_itertools/recipes.py")


def archive(record: dict, cache: Path) -> Path:
    base = record["base"]
    path = cache / f"{base}.tgz"
    if not path.exists():
        url = f"https://codeload.github.com/more-itertools/more-itertools/tar.gz/{base}"
        with urllib.request.urlopen(url, timeout=60) as response:
            data = response.read(10_000_000)
        if hashlib.sha256(data).hexdigest() != record["sha256"]:
            raise ValueError(f"Unexpected archive for {base}")
        cache.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
    if hashlib.sha256(path.read_bytes()).hexdigest() != record["sha256"]:
        raise ValueError(f"Bad cached archive {path}")
    return path


def prepare(number: str, record: dict, cache: Path, out: Path) -> None:
    prefix = f"more-itertools-{record['base']}/"
    with tarfile.open(archive(record, cache)) as tar:
        root = out / number
        root.mkdir(parents=True, exist_ok=False)
        (root / "src/more_itertools").mkdir(parents=True)
        for name in FILES:
            (root / "src" / name).write_bytes(tar.extractfile(prefix + name).read())
        tests = tar.extractfile(prefix + "tests/test_more.py").read().decode()
    # Retain the existing test class, inheriting all of its tests alongside the PR additions.
    additions = (FIXTURES / f"{number}.txt").read_text(encoding="utf-8")
    tests += f"\n\nclass Checks({record['suite']}):\n{additions}"
    (root / "accept.py").write_text(tests, encoding="utf-8")
    public = (FIXTURES / f"public_{number}.py").read_bytes()
    (root / "public.py").write_bytes(public)
    task = {key: record[key] for key in ("issue", "start", "end", "base", "split")}
    task.update(id=f"more-itertools-{number}", target="more_itertools/more.py")
    (root / "task.json").write_text(json.dumps(task, indent=2) + "\n", encoding="utf-8")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cache", type=Path, default=Path(".cache"))
    parser.add_argument("--out", type=Path, default=Path("cases"))
    args = parser.parse_args()
    records = json.loads((FIXTURES / "tasks.json").read_bytes())
    for number, record in records.items():
        prepare(number, record, args.cache, args.out)
        print(f"Prepared {args.out / number} from {record['base']}")


if __name__ == "__main__":
    main()
