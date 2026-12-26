# What fixed the three regressions?

[Follow-up on 20 historical defects, the 128-example adapter and complete-module verification](transfer-v2.md)

For the four **development** issues the same Qwen3-4B checkpoint went from 1 to 4 verified fixes. It produced identical first replies in both arms of the final run. Every extra fix came on a retry. We inspected these failures while designing the policy. The strongest evidence is that the interface and feedback mattered on these specific issues. Generalization needs a separate test.

## Failure analysis

| more-itertools issue | Replaying the old approach | New behavior on the frozen 4B run |
| --- | --- | --- |
| [1309](https://github.com/more-itertools/more-itertools/pull/1309) · bucket | Both arms could already keep a false-valued callable validator | Same edit on call 1 |
| [1311](https://github.com/more-itertools/more-itertools/pull/1311) · all_unique | Three invalid source matches in the control. Restoring indentation in the old guided edit left an incorrect truth-value test. It still skipped elements. | The syntax tree identified a conditional on an optional argument. On call 2 the model changed `if key` to `if key is not None`. The additional checks included unhashable keys and early termination. |
| [1338](https://github.com/more-itertools/more-itertools/pull/1338) · replace | Changing the predicate left padding in the window. An empty list check passed the original suite but failed on an empty iterator. | The retry inspected the local helper. Call 2 repeated the default `fillvalue=None`. The tool flagged the repeat and identified the name compared by identity in the caller. On call 3 the model supplied `fillvalue=_marker`. |
| [1342](https://github.com/more-itertools/more-itertools/pull/1342) · chunked_even | The old guard ran after the buffer had already read the iterator. In a manual replay, moving exactly the same guard to the start passed all three suites. Fixing indentation alone did not. | Call 2 generated a guard at function entry. Negative sizes raise the expected exception and zero returns without reading input. |

The call-site policy was developed **after** a manual check that changing the fill value fixed 1338. The final prompt obtains parameter defaults, a short docstring and names compared by identity from the pre-fix file. No issue number, library symbol, reference patch or independent test is embedded in the policy. This is a strong hint when only one such name exists. The manual checks do not contribute to the model score.

### Development history

- The [original guided retry](../evaluation.md) tied the control at 1/4. Its suggestion list did not resolve the three failures.
- An early [unconstrained insertion prompt](soft-entry.json) scored 3/4 on the upstream suites but only 2/4 on rechecking. The extra acceptance on 1338 was spurious.
- With a constrained entry operation, the [4B adaptive policy](paired-4.json) passed 3/4 including the additional checks. The same policy yielded [0/4 on 3B](paired-3.json) and [1/4 on 7B](paired-7.json) after auditing. The 7B accepted count before auditing was 2/4. An early return on `if not iterable` missed single-pass iterators and bypassed validation of a zero window size.
- [Providing local helper documentation to both arms](helper-context.json) on 1338 solved 0/1 in either arm. A [call-site retry](context-initial.json) localized the problem, but the model supplied the same default twice. We then added feedback for explicitly repeated literal defaults and froze the policy before the six additional tasks.
- The first call-site run and all frozen runs required the audit during execution. Earlier comparisons recorded supplemental checks after generation.

## Frozen comparisons

The control is mini-SWE-agent 3.1.0 `DefaultAgent` using our restricted local adapter, shared public test and preselected Python range. This comparison evaluates changes to retries and editing operations. It does not benchmark the full upstream shell client. The challenger can insert a guard and read one helper contract on a retry. No independent result can trigger another generation.

| Frozen policy on four development tasks | Default | Contextual | Calls | Input + output tokens |
| --- | ---: | ---: | ---: | ---: |
| [Qwen2.5-Coder 3B](final-3.json) | 0/4 | 0/4 | 12 → 12 | 11,593 → 8,613 |
| [Qwen2.5-Coder 7B](final-7.json) | 0/4 | 2/4 | 12 → 10 | 11,670 → 7,072 |
| [Qwen3 4B](final-4.json) | 1/4 | 4/4 | 10 → 8 | 10,357 → 6,336 |

For calls and tokens the left figure is the default run. The right figure is the contextual run. Wall times are recorded in the linked results. The 3B and 7B models were evaluated with the same frozen policies on the same task snapshots.

The 7B contextual run fixed 1309 and 1338. On 1342 its last guard raised on both negative and zero sizes, although zero requires an empty result. Its 1309 patch used a callability check, which can change the treatment of invalid inputs outside our tests. Passing a suite does not establish equivalence for all possible inputs.

Qwen2.5-Coder 3B and 7B form the within-family comparison. Qwen3-4B has a different generation, training mix and specialization. A size-only effect cannot be estimated from these three checkpoints. Each cell covers a single paired run per case. Same decoding settings do not guarantee identical generations on every server run. Per-task records flag any differences in first replies.

On the 4B development run, the public suite executed seven proposed candidates in each arm. The contextual policy used 8 calls instead of 10. Total reported tokens fell from 10,357 (9,797 input and 560 output) to 6,336 (5,971 input and 365 output), a 38.8% reduction. Aggregate wall time was 50.441 s and 48.239 s respectively. These timings include sandbox checks and allow shared prefix caching. Small differences are noisy. No direct measurement of human time, monetary savings or energy use was made.

### Transfer check

We selected six short [QuixBugs](https://github.com/jkoppel/QuixBugs/tree/4257f44b0ff1181dedaedee6a447e133219fcebf) programs after freezing the policy. They are distinct from all 20 training candidates. The tested model was the unchanged Qwen3-4B. The 0.5B adapter did not participate. Each program had one new public failure, its complete upstream JSON suite and two new audit cases. The six suites contain 31 upstream tests and 12 audit cases. Original programs failed and reference programs passed each of the three stages. The reference was used only for checking the fixture. These are selected small algorithm exercises with known source ranges. They may appear in model pretraining.

[The paired report](quix-eval.json) shows one verified fix in each arm, the same first-attempt GCD repair. The initial messages matched for every task. The first replies differed on the parentheses task. Neither arm fixed that issue.

| 4B on six additional tasks | Default | Contextual |
| --- | ---: | ---: |
| Public pass | 3/6 | 5/6 |
| Independently accepted | 1/6 | 1/6 |
| Rejected after public success | 2 | 4 |
| Calls | 13 | 12 |
| Input tokens | 7,225 | 4,749 |
| Output tokens | 842 | 1,451 |
| Recorded seconds | 62.641 | 92.222 |

The challenger special-cased public inputs on parentheses and the next palindrome. Independent tests rejected those changes. It also failed independent checks on reverse Polish evaluation and infix conversion. Both policies exhausted their budgets on the power set. Constraining a retry to an entry guard can encourage example-specific shortcuts when the real bug is deeper in the algorithm. Requiring independent checks prevented these shortcuts from being exported as verified examples.

Inputs plus outputs fell by 23.1%, while elapsed time increased by 47.2%. Completion tokens increased, and the challenger executed 11 proposed candidates against the control's 9. Shared CPU load and prompt caching can affect timings. **The six extra cases showed no gain in verified repairs.** Preserve independent acceptance and rejection records. Keep these retry policies opt-in and test on new repository issues before making a product or cost-saving claim.

## Student

[Training metrics](quix-training.json) · [Single attempt](transfer.json) · [Three-call limit](transfer-loop.json)

We started from a fresh Qwen2.5-Coder-0.5B-Instruct. A separate [training script](../../scripts/quix_training.py) normalized Python source with `ast.unparse` and derived one-line edits from the pinned QuixBugs corrections. Of 20 candidates, 17 had a reproducing public input, a failing suite on other inputs and a reference edit passing both. The excluded IDs were `knapsack`, `levenshtein` and `quicksort`. These labels came from reference solutions. No more-itertools fix or evaluation trace entered this adapter. The original train/dev labels for more-itertools concern the older pilot. The new evaluation checks all four IDs against adapter provenance.

| Metric | Base | LoRA enabled |
| --- | ---: | ---: |
| Mean training loss across examples | 1.156738 | 0.218562 |
| Single-call edits reaching the public sandbox | 0/4 | 3/4 |
| Single-call independently accepted | 0/4 | 0/4 |
| Public candidate executions under the three-call limit | 0/12 | 4/12 |
| Three-call independently accepted | 0/4 | 0/4 |

The 17 examples provided 469 supervised completion tokens per epoch. Two epochs updated 540,672 parameters over 34 steps using rank 8 on query and value projections. Post-training losses matched after reloading on a fresh base. Under the three-call limit the adapter yielded four failed public executions, four duplicate edits and four invalid edits. Every base attempt was invalid. Formatting and source matching improved on these examples. Verified repair did not improve.

A repeat export revealed a varying Python generator address in the public failure for `flatten`. The run used the original 17 records. New exports mask these addresses, so a regenerated prompt and its token count can differ. Two fresh normalized exports matched byte for byte. The archived training records match both exports after applying only this normalization. The reference edits are unchanged.

The single-call test used the default controller. The retry test used the first contextual policy before the last explicit-default hint. Both controls disabled the adapter on the same base and used greedy Transformers generation up to 192 new tokens per call without JSON grammar constraints. The 3B, 4B and 7B runs used a different protocol. The adapter is a small supervised patch-generation experiment. It was never applied to Qwen3-4B.

## Replay

Run these commands after installing the package and sandbox tools in the [quick start](../../README.md). No model is needed to replay the final audited edits. These commands check the saved source fingerprints and audit hashes, reconstruct the edited files and rerun all three test stages. They verify accepted edits only. They do not regenerate the model replies or establish that every unaccepted task was impossible.

~~~bash
python scripts/prepare.py
python scripts/quix_eval.py --out runs/quix
for size in 3 4 7; do
  python scripts/review_pairs.py cases --replay "docs/experiments/final-$size.json"
done
python scripts/review_pairs.py runs/quix/cases --audit-dir runs/quix/audit \
  --replay docs/experiments/quix-eval.json
~~~

The final more-itertools runs use 4 public probes, 36 tests drawn from four historical upstream test classes and 10 [additional tests](../../scripts/audit). This is a subset of the upstream project. Source excerpts and edits are covered by the applicable [more-itertools](../../scripts/fixtures/LICENSE.more-itertools) and [QuixBugs](../../scripts/fixtures/LICENSE.QuixBugs) licenses.

## Live reproduction

The measured runs used Python 3.12.16 on Linux, Python 3.13.5 in each sandbox and llama.cpp b13721 on CPU. Use one server slot, eight threads, 6,144 context tokens and the settings below. Each policy gets temperature 0, seed 421 and up to three calls of 480 generated tokens. Arm order alternates by case and the runner checks the fingerprint and first prompt for equality. The model label must match the server checkpoint. Each run requires a fresh output directory.

| Model source | Q4_K_M SHA-256 |
| --- | --- |
| [Qwen2.5-Coder-3B](https://huggingface.co/bartowski/Qwen2.5-Coder-3B-Instruct-GGUF) | `3da3afe6cf5c674ac195803ea0dd6fee7e1c228c2105c1ce8c66890d1d4ab460` |
| [Qwen3-4B-Instruct-2507](https://huggingface.co/unsloth/Qwen3-4B-Instruct-2507-GGUF) | `3605803b982cb64aead44f6c1b2ae36e3acdb41d8e46c8a94c6533bc4c67e597` |
| [Qwen2.5-Coder-7B](https://huggingface.co/bartowski/Qwen2.5-Coder-7B-Instruct-GGUF) | `1664fccab734674a50763490a8c6931b70e3f2f8ec10031b54806d30e5f956b6` |

~~~bash
llama-server -m "$MODEL_PATH" --host 127.0.0.1 --port 8080 --no-webui --no-mmproj \
  -t 8 -tb 8 -np 1 -c 6144 --cache-ram 256 --no-warmup -b 512 -ub 256 -fa on --jinja
~~~

In another terminal with the package installed, use the 4B checkpoint for both sets. For each of the other two models, change the label and output directory and repeat the first command against its server.

~~~bash
python scripts/paired.py cases --challenger contextual --audit-dir scripts/audit \
  --model Qwen3-4B-Instruct-2507-Q4_K_M --out runs/final4
python scripts/paired.py runs/quix/cases --challenger contextual --audit-dir runs/quix/audit \
  --model Qwen3-4B-Instruct-2507-Q4_K_M --out runs/transfer4
python scripts/review_pairs.py cases runs/final4
python scripts/review_pairs.py runs/quix/cases runs/transfer4 --audit-dir runs/quix/audit
~~~

Use `--include-edits` only for reviewed public diffs. The optional `scripts/helper_context.py cases --out runs/enriched` builds the earlier diagnostic inputs for eligible cases only. Never mix results from these changed prompts into the original pairs.

With the [training environment](../training.md) active, reproduce the adapter as follows. The final command uses the current policy, which includes the last hint added after the recorded student experiment.

~~~bash
python scripts/quix_training.py --out runs/quix-train.jsonl
export HF_HUB_OFFLINE=1
python scripts/train_lora.py runs/quix-train.jsonl --base .cache/student \
  --out runs/quix-adapter --epochs 2
python scripts/check_student.py cases --all-disjoint --base .cache/student \
  --adapter runs/quix-adapter --out runs/single.json
python scripts/check_student.py cases --all-disjoint --base .cache/student \
  --adapter runs/quix-adapter --budget 3 --policy contextual \
  --audit-dir scripts/audit --out runs/retries.json
~~~
