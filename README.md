<p align="center"><a href="README.zh-CN.md">简体中文</a> · <strong>English</strong></p>

<h1 align="center">
  <img src="assets/repair-loop.png" width="560" alt="Repair Loop">
</h1>

**Repair Loop turns a reproducible Python failure into a patch for review or a trace of what went wrong.**

A local coding agent proposes changes. Repair Loop tests each candidate in a fresh Linux sandbox. The agent can learn from public test failures, while a separate test suite checks whether the patch actually fixes the problem.

[Run the verifier](https://github.com/ltan0136/repair-loop/blob/f54253769097828f712b6da0c70b5a5cbd53ecd7/README.md#try-the-verifier-without-a-model) · [Explore the Black example](https://github.com/ltan0136/repair-loop/blob/f54253769097828f712b6da0c70b5a5cbd53ecd7/docs/jobs.md) · [Compare retry policies](https://github.com/ltan0136/repair-loop/blob/f54253769097828f712b6da0c70b5a5cbd53ecd7/docs/experiments/transfer-v2.md)

## Why check a patch twice?

A patch for the Black formatter passed all three local checks for reading an empty file. Formatting an empty string still failed. A second stage located the other affected function. After formatting, the combined patch passed all 66 upstream test methods in the example on Python 3.8.20.

| Step | What happens |
| --- | --- |
| Reproduce | Start with a source snapshot, a failing example and a permitted edit scope. |
| Repair | Propose a change, run it in isolation and retry within the call budget. |
| Verify | Test the candidate against cases the agent never sees. For staged repairs, check the combined patch too. |
| Review | Inspect the trace and, if accepted, the patch. The maintainer decides whether to merge. |

## Try the implementation

The code and experiments are in [PR #1](https://github.com/ltan0136/repair-loop/pull/1). To reproduce the documented results, start from the [tested revision](https://github.com/ltan0136/repair-loop/tree/f54253769097828f712b6da0c70b5a5cbd53ecd7) and follow the [setup and usage guide](https://github.com/ltan0136/repair-loop/blob/f54253769097828f712b6da0c70b5a5cbd53ecd7/README.md). You can check the sandbox using recorded edits before loading a model.

On 20 historical defects with preselected edit regions across eight repositories, Qwen3-4B passed 6 cases with the original controller and 8 with grounded retries. The Black walkthrough is a separate development example. The experiment did not measure engineering time saved.

---

A local coding agent for repairing reproducible Python regressions and checking candidate patches in isolation.
