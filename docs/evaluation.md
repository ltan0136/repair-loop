# Original pilot of guided retries

For the subsequent failure analysis, new policies and additional test suites, see [the follow-up experiments](experiments/README.md).

**The pilot found no extra accepted patch.** Both policies fixed the same bug on the first attempt. No live retry rescued a failed task. The guided policy consumed fewer tokens but ran more candidates and took longer in this run. Keep the comparison and independent verifier. Treat the retry policy as experimental.

| Final paired run | Default | Guided recovery |
| --- | ---: | ---: |
| Accepted tasks | 1/4 | 1/4 |
| Accepted only by this policy | 0 | 0 |
| Model calls | 10 | 10 |
| Input tokens | 9,812 | 8,992 |
| Output tokens | 564 | 540 |
| Candidate executions on public tests | 7 | 9 |
| Elapsed seconds across four tasks | 56.234 | 71.372 |

The first prompts and the first model replies matched byte for byte within each pair. Overall token count fell by 8.1%. Elapsed time increased by 26.9%. These are descriptive measurements. Input and output tokens have different costs, and a shared local server can reuse prompt prefixes. No per-token API spend, power consumption, review time or human-only baseline was measured. The data cannot establish labor or monetary savings.

| PR | Default | Guided recovery |
| --- | --- | --- |
| [1309](https://github.com/more-itertools/more-itertools/pull/1309) | Accepted on call 1 | Same patch, all 10 independent tests passed |
| [1311](https://github.com/more-itertools/more-itertools/pull/1311) | Three invalid edits | One invalid edit followed by two failing public runs |
| [1338](https://github.com/more-itertools/more-itertools/pull/1338) | Three failing public runs | Three failing public runs |
| [1342](https://github.com/more-itertools/more-itertools/pull/1342) | Three failing public runs | Three failing public runs |

The accepted edit kept a supplied validator even if its truth value was false. Both emitted diffs applied cleanly to fresh snapshots with `git apply`, and the resulting source hashes matched the verified candidate. See the [per-task record](pilot.json). After preparing the cases, run `python scripts/recheck.py cases` to independently replay the accepted edits without an LLM.

### What was measured

Four historical more-itertools bugs were run from their pre-fix revisions. Both arms ran in alternating order on one CPU host with one llama.cpp slot. Each got the same source range, public test, issue, initial prompt, temperature 0, seed 421, up to three calls and 480 output tokens per call. We checked matching initial messages and task fingerprints. Only an accepted patch counts. Failed attempts still count toward calls and tokens.

* The teacher was [Qwen3-4B-Instruct-2507 Q4_K_M](https://huggingface.co/unsloth/Qwen3-4B-Instruct-2507-GGUF), SHA-256 `3605803b982cb64aead44f6c1b2ae36e3acdb41d8e46c8a94c6533bc4c67e597`. The server used llama.cpp b13721, eight threads, one slot and 6,144 context tokens. Host Python was 3.12.16 and sandbox Python was 3.13.5.
* The control used mini-SWE-agent 3.1.0 `DefaultAgent` with full history and the shared local model and edit adapters. It is a control for the retry policy only. A run of the upstream shell CLI would answer a different question.
* The treatment rebuilt the retry prompt with the original excerpt, public feedback and up to five unique statements from Python's syntax tree. It included the first executable statement and ranked the rest by issue word overlap. Duplicate source hashes skipped execution.
* All four public probes and all four independent suites failed on the originals. The latter contained 36 tests in total. Each case used a single upstream test class plus the PR's added methods. The full upstream suite was outside this pilot.

### Development history

These are exploratory runs on the same four cases. We inspected failures and changed prompts and the edit protocol between iterations. The four iterations do not constitute 16 independent tasks.

| Experiment | Default accepted | Recovery accepted | Observation |
| --- | ---: | ---: | --- |
| Numeric line edits with an example | 0/4 | 0/4 | The model copied example line numbers. Test duration strings also varied between prompts. |
| Line ranges, wider excerpts and summaries | 0/4 | 0/4 | Invalid multi-line output frequently exhausted the budget. Durations were removed from the feedback. |
| Exact text replacement | 1/4 | 1/4 | Both solved the validator issue on their first try. |
| Exact replacement with statement suggestions | 1/4 | 1/4 | More proposals reached execution. No extra task passed. |

### What the tests establish

The Linux integration tests use controlled model replies to exercise a failing patch followed by a successful correction. They also check that a patch overfitted to the public case is rejected and that the agent cannot retry on private feedback. These tests exercise control flow separately from live model performance. The real accepted candidate needed no retry.

The two accepted trajectories deduplicated to one training example. A separate CPU run fine-tuned a Qwen2.5-Coder-0.5B-Instruct student on that example. It trained 540,672 LoRA parameters for one step on 43 completion tokens. Training loss changed from 0.526618 to 0.453601. After saving and reloading onto a fresh base, per-example loss matched to six decimal places. See the [training procedure and limitations](training.md). We then disabled and enabled the adapter on the same student and tested the two development issues, 1338 and 1342. Both variants scored **0/2**. All four generations reached the 192-token cap and failed the edit parser. No student patch reached the sandbox for candidate testing. This comparison measures one-shot generation without a JSON grammar. It cannot separate formatting failures from code-repair ability or show a generalization gain. [Student results](student-eval.json)

### Decision before expansion

Freeze the policies and use fresh, repository-disjoint issues. Record time spent packaging each task, reviewing each solution, correcting rejected patches and handling manual fallbacks. Include failed attempts in total compute cost. Compare cost per independently accepted change against a human-only workflow and the same model with the default policy. A useful improvement would reduce total cost without increasing regressions. This pilot gives no basis for a production deployment or a standalone product claim.
