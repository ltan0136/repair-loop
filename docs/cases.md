## A repair case

Create a directory with four inputs. Put only the necessary importable Python modules under `src/`. For a working example run `python scripts/prepare.py` and inspect `cases/1311/`.

| Path | Purpose |
| --- | --- |
| `task.json` | Describes the original revision, issue and allowed range |
| `src/` | UTF-8 source snapshot with LF line endings and no symlinks |
| `public.py` | Defines a `unittest.TestCase` named `Checks`. The agent sees this suite and its failures |
| `accept.py` | Defines another `Checks` class. Reserved for the final decision |

~~~json
{
  "id": "package-issue-123",
  "base": "replace-with-source-commit",
  "split": "dev",
  "issue": "Describe the bug and required behavior.",
  "target": "package/module.py",
  "start": 10,
  "end": 42
}
~~~

Line numbers are one-based and inclusive. Use `train`, `dev` or `test`. Verify the revision yourself for custom cases. The case fingerprint includes the source files, both suites and the metadata. Keep secrets, build artifacts, credentials and unrelated files out of the snapshot and the prompts.

### Decision procedure

1. Capture all inputs once. The public suite must complete and demonstrate a failure on the original source.
2. Ask the local model for one exact text replacement. The old text must occur exactly once within the selected range. A malformed edit, unchanged text or repeated proposal consumes one call.
   With `adaptive` or `contextual`, an explicit entry operation can insert statements before the first executable statement in a single visible function. This preserves its docstring. If a literal multiline edit fails to parse, the adapter can retry parsing with relative indentation restored. No extra model call is made.
3. Rebuild from the original source for each attempt. Only public failure information can guide the next attempt. Stop searching at a public pass with the expected test IDs. The optional `grounded` policy can veto an apparent copy of a public example before selection. This heuristic can reject a correct constant or overlook a shortcut.
4. Run the independent suite against the original. Require a failure, then test the selected candidate in another clean environment. The same test IDs must complete and pass. Skips, expected failures, early exits without a result and timeouts cannot authorize a patch.
   If an additional audit file was supplied, repeat the same check with that suite before accepting the candidate. Its hash is part of the pairing checks.
5. Return a unified diff only after acceptance. The independent result never feeds a retry. A failed candidate can still be reconstructed from its recorded public edit and pinned input.

### Trust boundary

The host orchestrator reads reviewed task files. The optional `contextual` and `grounded` retries can include a helper signature and a docstring excerpt, up to 240 and 400 characters respectively, from elsewhere in the target module. Review the full module before selecting this policy. The editable range remains unchanged. The orchestrator sends requests only to the configured loopback port, follows no redirects and provides no shell tool. The server must be under your control. The independent suite is absent from model messages and public checks. During final verification the candidate and acceptance code necessarily share the test interpreter.

On Linux the runner requires `unshare` and `bwrap`. It clears the environment, separates network, PID, IPC and mount namespaces, exposes system libraries, source and one check file read-only, and supplies a fresh temporary filesystem. The default check has a 15-second wall deadline and per-process CPU, address space, file size, process and descriptor limits. The historical Black suite uses a 40-second wall deadline per method. A clean, standalone interpreter directory can be selected by the operator for that run. It is mounted read-only and must contain no private files. The optional Ruff formatter runs in a separate sandbox with only the submitted text on stdin and a trusted executable. Missing isolation tools fail closed. The runner does not install packages or run a repository setup script.

Use a disposable, credential-free worker for anything beyond reviewed examples. This prototype shares the kernel, mounts `/usr` and cannot establish integrity against malicious in-process test tampering. It offers no multi-tenant guarantee, aggregate cgroup limits or proof of functional correctness outside the tests. Review the patch before use. The CPU training script reads only trusted local data and runs separately from the sandbox.
