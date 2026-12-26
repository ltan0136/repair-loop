# Reproduce a staged repair on a complete Python module

The standalone `run` command accepts a preselected region. The `job` command takes an allowed file and ordered public reproductions, locates each failure in its traceback, then builds a single review patch. The developer supplies the issue, tests and source snapshot. A job can abstain. There is no direct commit, merge, production deployment or shell access from a model.

## Black example

[Black issue fixture 17 in BugsInPy](https://github.com/soarsmu/BugsInPy/tree/master/projects/black/bugs/17) covers two failures. A change to the byte decoder can pass all three localized checks while leaving string formatting broken. We observed that exact [split verdict](experiments/black-gate.json) on a Qwen3-4B patch. The test for empty files passed, and the test for empty strings failed. The upstream change touched two functions. This example became a development case after that discovery.

The preparer verifies the hashes of the [pre-fix source](https://github.com/psf/black/tree/bbc09a4f013f2a584f143f3f5e3f76f6082367d4), parser files, three dependency wheels and the [upstream test module](https://github.com/psf/black/blob/7fc6ce990669464f5172b63fafa3724f5f308be3/tests/test_black.py). It reads Python sources directly from the wheels. The two original tests run with the full `black.py` module and its parser. Only the selected methods run. The original and upstream-fixed modules must fail and pass, respectively, on each stage suite and on the integration suite. This uses the worker's system Python and compatible pure-Python dependencies. It does not recreate the historic Python 3.8.3 environment.

Install the [Linux prerequisites](../README.md) and start a schema-capable loopback server. Keep the dependency downloads outside the worker where possible. Use fresh paths for each run.

~~~bash
python -m pip download --no-deps --only-binary=:all: --dest .cache/black \
    appdirs==1.4.4 click==7.1.2 attrs==19.3.0
python scripts/black_job.py --out runs/black-input
repair-loop job runs/black-input --model Qwen3-4B-Instruct-2507-Q4_K_M \
    --policy grounded --budget 3 --max-tokens 192 --timeout 600 --out runs/black-output
python scripts/replay_job.py runs/black-input --record runs/black-output > runs/job.json
python scripts/replay_job.py runs/black-input --replay runs/job.json
~~~

The last two commands rerun the sandbox with the recorded replies, comparing stage decisions, input fingerprints and the patch digest. Only share records after reviewing every reply. [Black license](../scripts/fixtures/LICENSE.black).

## Bring an issue

Create a reviewed directory with the following files. The number of issues determines the number of stages, from one through eight.

| Path | Contents |
| --- | --- |
| `job.json` | Job ID, base revision, one authorized target path and an ordered array of issue descriptions |
| `src/` | Immutable snapshot of necessary UTF-8 Python modules and text resources. Include only regular files and no tests or credentials |
| `public-1.py`, `public-2.py`, … | One executable public reproduction per stage. A failure must include a frame inside the approved target function |
| `accept-1.py`, `accept-2.py`, … | Separate checks for each stage, withheld from the model |
| `integration.py` | Final regression suite, also withheld. It must fail on the original module and pass on the complete patch |

~~~json
{
  "id": "empty-inputs",
  "base": "reviewed-source-commit",
  "target": "black.py",
  "issues": [
    "Decode empty sources without indexing an empty list.",
    "Formatting an empty string must return an empty string."
  ]
}
~~~

Each suite defines a `unittest.TestCase` named `Checks`. Public suites run in order against the latest accepted in-memory version of the file. The last visible frame in the target points to the smallest enclosing function. At most 22 lines on each side of the exception can be changed. A green baseline, an assertion with no matching source frame, an infrastructure error or an independent rejection stops the job. Only public feedback can lead to another attempt. The call budget is per stage.

After all stages, the worker reruns earlier public and acceptance suites with their respective previous snapshots and the combined change. Then it tests the original and combined file against the integration suite. It writes a private `job-result.json` and, only on success, atomically publishes `accepted.patch` to the fresh output directory. No intermediate patch is released. Job logs are separate from training exports. Use `git apply --check` on a clean matching checkout before review.

Treat this as a single-worker prototype. Use a disposable Linux environment without secrets, enforce an external job deadline and restrict artifact access. The [sandbox limits and trust assumptions](cases.md#trust-boundary) apply to every check. Passing selected checks cannot certify the entire repository.
