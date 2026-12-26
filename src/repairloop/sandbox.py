"""Run one trusted unittest suite in a fresh network and mount namespace."""

import json
import os
import re
import signal
import subprocess
import tempfile
from dataclasses import dataclass
from pathlib import Path

RUNNER = """
import importlib.util, json, sys, unittest
sys.path.insert(0, '/src')
spec = importlib.util.spec_from_file_location('checks', '/check.py')
module = importlib.util.module_from_spec(spec)
sys.modules['checks'] = module
spec.loader.exec_module(module)
suite = unittest.defaultTestLoader.loadTestsFromTestCase(module.Checks)
ids = [case.id() for case in suite]
result = unittest.TextTestRunner().run(suite)
if not ids or result.testsRun != len(ids) or result.skipped or result.expectedFailures:
    sys.exit(2)
print('REPAIR_RESULT=' + json.dumps(ids), flush=True)
sys.exit(0 if result.wasSuccessful() else 1)
"""


@dataclass(frozen=True)
class Check:
    status: str
    tests: tuple[str, ...] = ()
    detail: str = ""

    def summary(self):
        return {"status": self.status, "count": len(self.tests)}


def isolated_command(root: Path, bindings: list[str]) -> list[str]:
    cmd = [
        "/usr/bin/unshare",
        "-r",
        "-n",
        "--",
        "/usr/bin/bwrap",
        "--clearenv",
        "--new-session",
        "--die-with-parent",
        "--unshare-pid",
        "--unshare-ipc",
        "--unshare-uts",
    ]
    for path in ("/usr", "/lib", "/lib64"):
        if Path(path).is_dir():
            cmd.extend(["--ro-bind", path, path])
    return (
        cmd
        + bindings
        + [
            "--symlink",
            "usr/bin",
            "/bin",
            "--proc",
            "/proc",
            "--dev",
            "/dev",
            "--tmpfs",
            "/tmp",
            "--ro-bind",
            str(root / "src"),
            "/src",
            "--ro-bind",
            str(root / "check.py"),
            "/check.py",
            "--chdir",
            "/src",
            "--setenv",
            "PATH",
            "/usr/bin",
            "--setenv",
            "HOME",
            "/tmp",
            "--setenv",
            "LANG",
            "C.UTF-8",
            "/usr/bin/prlimit",
            "--cpu=10",
            "--as=1073741824",
            "--nofile=128",
            "--fsize=1048576",
            "--nproc=64",
            "--",
        ]
    )


def command(root: Path, *, python_root: Path | None = None) -> list[str]:
    bindings = []
    interpreter = "/usr/bin/python3"
    if python_root is not None:
        # Only an operator-selected standalone installation may be mounted here.
        runtime = python_root.resolve(strict=True)
        executable = (runtime / "bin/python3").resolve(strict=True)
        if (
            not executable.is_relative_to(runtime)
            or not executable.is_file()
            or not (runtime / "lib").is_dir()
            or runtime == Path("/")
        ):
            raise ValueError("Expected an isolated standalone Python installation")
        bindings.extend(["--ro-bind", str(runtime), "/runtime"])
        interpreter = "/runtime/bin/python3"
    return isolated_command(root, bindings) + [
        interpreter,
        *(["-u"] if python_root is not None else []),
        "-I",
        "-S",
        "-B",
        "-c",
        RUNNER,
    ]


def run_check(
    files: dict[str, str], checks: str, *, timeout: float = 15, python_root: Path | None = None
) -> Check:
    with tempfile.TemporaryDirectory() as tmp, tempfile.TemporaryFile() as log:
        root = Path(tmp)
        for name, source in files.items():
            if Path(name).is_absolute() or ".." in Path(name).parts:
                raise ValueError("Expected a relative source path")
            path = root / "src" / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(source, encoding="utf-8")
        (root / "check.py").write_text(checks, encoding="utf-8")
        with subprocess.Popen(
            command(root, python_root=python_root),
            env={"PATH": "/usr/bin"},
            stdin=subprocess.DEVNULL,
            stdout=log,
            stderr=subprocess.STDOUT,
            start_new_session=True,
        ) as proc:
            try:
                code = proc.wait(timeout=timeout)
            except subprocess.TimeoutExpired:
                try:
                    os.killpg(proc.pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass
                proc.wait()
                return Check("timeout")
        log.seek(0)
        output = log.read(1 << 20).decode("utf-8", "replace").rstrip()
    detail, marker, payload = output.rpartition("\nREPAIR_RESULT=")
    if marker and code in (0, 1):
        try:
            ids = json.loads(payload)
        except ValueError:
            ids = None
        if isinstance(ids, list) and ids and all(isinstance(i, str) for i in ids):
            detail = re.sub(r"Ran (\d+) tests? in \d+\.\d+s", r"Ran \1 tests", detail)
            return Check("pass" if code == 0 else "fail", tuple(ids), detail[-1600:])
    return Check("incomplete", detail=output[-1600:])
