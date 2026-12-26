# Does the repair policy transfer?

The controlled 4B run verified **6/20 with the default controller and 8/20 with grounded retries**. The 0.5B student solved zero with and without LoRA. The staged [Black case study](../jobs.md) provides separate evidence of integration-level repair. It cannot be added to the 20 scores.

[Reproduction guide](../reproduce-transfer.md) · [20 pinned sources](../../scripts/fixtures/historical.json) · [Original four and six](README.md) · [Model-generated Black patch after formatting](black-review.diff)

## Paired results

| Model | Policy | Local acceptance | First + retry | Rejected after public pass | Calls | Prompt tokens | Output tokens |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| [4B Q4_K_M](historical-larger.json) | default | 6/20 | 6 + 0 | 2 | 32 | 15,009 | 2,004 |
| [4B Q4_K_M](historical-larger.json) | grounded | 8/20 | 7 + 1 | 2 | 31 | 13,271 | 1,967 |
| [0.5B BF16](historical-base.json) | default | 0/20 | 0 + 0 | 0 | 40 | 18,058 | 1,082 |
| [0.5B BF16](historical-base.json) | grounded | 0/20 | 0 + 0 | 0 | 40 | 15,745 | 1,112 |
| [0.5B BF16 + LoRA](historical-tuned.json) | default | 0/20 | 0 + 0 | 0 | 40 | 18,451 | 1,127 |
| [0.5B BF16 + LoRA](historical-tuned.json) | grounded | 0/20 | 0 + 0 | 0 | 40 | 16,213 | 1,016 |

Task inputs, initial prompts and audit files matched across six arms. Same initial text does not force identical replies. The 4B first replies matched on 19 of 20 tasks. The budget is per task, including invalid and repeated edits. Timing fields in the recorded JSON include uncontrolled CPU contention and are unsuitable for comparing cost.

- Grounded alone solved `scrapy-18` and `youtube-dl-17`. It retained all six fixes accepted under default.
- The two arms consumed 17,013 and 15,238 total tokens respectively (-10.4%). Token counts weight prompts and completions equally. There were no API charges measured, reviewer time logs or matched manual baselines.

There were 2 gains and 0 losses with the new 4B policy. An exploratory two-sided exact sign test over discordant pairs yields p = 0.500. Tasks are selected and clustered by repository, so this calculation cannot establish a population-wide effect. Do not promise labor savings or enable the policy by default from this run.

Each of the 14 locally accepted 4B submissions (eight distinct changed modules) was reconstructed from the saved action, checked again against all three suites, mapped to the original path, applied with Git in a disposable copy and parsed as a module. [The resulting file digests](projection-checks.json) identify which patches were checked. Applying cleanly is weaker than passing repository tests.

### What the extra checks caught

[Replaying the same 20 default first replies](first-reply.json) without new generation isolated one edit-handling gain. Default accepted six first actions. Both contextual and grounded accepted seven. On youtube-dl 17 the proposed guard had relative indentation. The existing reindent operation restored it. That gain predates the new retry prompt. No live multi-call run of the older contextual policy was included on these 20 cases.

In Scrapy 18 the first grounded proposal tried to change a helper outside the editable range. The second supplied a Latin-1 encoding at the call site. It passed the three checks. Default exhausted the same two calls. This shows one recovery after an invalid edit. The two live first replies were identical on both gained cases. The only 4B first-reply difference was thefuck 13, which both failed.

In Black 17 an accepted decoder change still failed the upstream empty-string formatting test. The [projection record](projection-checks.json) includes the two upstream verdicts for each arm. We then prepared a separate two-stage job, using public errors to locate both functions. The model generated two changes. Two additional self-formatting checks exposed a style regression. An isolated Ruff pass retained the syntax tree and restored the original quote style. On Python 3.8.20, the original passed 64 of the 66 methods in the upstream test class, the upstream fix passed 66, and the formatted model patch passed 66. See the [job evidence](black-job.json), [formatting receipt](black-formatted.json), [raw 3.13 results](black-initial-suite.json) and [3.8 results](black-final-suite.json). This was a post-hoc engineering investigation. It changes no held-out scores.

### Task ledger for 4B

| Pinned source | Default | Grounded | Same first reply |
| --- | --- | --- | --- |
| [black-17](https://github.com/psf/black/blob/bbc09a4f013f2a584f143f3f5e3f76f6082367d4/black.py#L602) | pass on 1 | pass on 1 | yes |
| [cookiecutter-03](https://github.com/cookiecutter/cookiecutter/blob/5c282f020a8db7e5e7c4e7b51b010556ca31fb7f/cookiecutter/prompt.py#L61) | exhausted | exhausted | yes |
| [luigi-24](https://github.com/spotify/luigi/blob/572fce617a3b8133983cdee2b2cc336a65af5abe/luigi/contrib/spark.py#L268) | pass on 1 | pass on 1 | yes |
| [scrapy-02](https://github.com/scrapy/scrapy/blob/f02c3d1dcf3e4880388d19e961e7911be5dc54ff/scrapy/utils/datatypes.py#L317) | rejected | rejected | yes |
| [scrapy-17](https://github.com/scrapy/scrapy/blob/ebef6d7c6dd8922210db8a4a44f48fe27ee0cd16/scrapy/utils/response.py#L48) | pass on 1 | pass on 1 | yes |
| [scrapy-18](https://github.com/scrapy/scrapy/blob/41588397c04356f2b0c393b61ed68271a08d6ccd/scrapy/responsetypes.py#L60) | exhausted | pass on 2 | yes |
| [scrapy-29](https://github.com/scrapy/scrapy/blob/5c4666a3d489bd3efa2e188de58721a125a5bfad/scrapy/utils/request.py#L73) | pass on 1 | pass on 1 | yes |
| [thefuck-01](https://github.com/nvbn/thefuck/blob/2ced7a7f33ae0bec3ffc7a43ce95330bdf6cfcb9/thefuck/rules/pip_unknown_command.py#L14) | exhausted | exhausted | yes |
| [thefuck-13](https://github.com/nvbn/thefuck/blob/2af65071d84a7d1d14a4126364d9b4c9b5241f3c/thefuck/rules/git_branch_exists.py#L8) | exhausted | exhausted | no |
| [thefuck-15](https://github.com/nvbn/thefuck/blob/3a39deb485995e67afb1919972cd1c9aaedf4c32/thefuck/rules/git_add.py#L7) | exhausted | exhausted | yes |
| [tornado-09](https://github.com/tornadoweb/tornado/blob/c9d2a3fa573987629ad576e991c2f3b65f4daab4/tornado/httputil.py#L592) | pass on 1 | pass on 1 | yes |
| [tqdm-01](https://github.com/tqdm/tqdm/blob/8cc777fe8401a05d07f2c97e65d15e4460feab88/tqdm/contrib/__init__.py#L24) | exhausted | exhausted | yes |
| [tqdm-07](https://github.com/tqdm/tqdm/blob/caefe02fd6f3165e5634460ab20caf4c60400120/tqdm/_main.py#L92) | exhausted | exhausted | yes |
| [youtube-dl-03](https://github.com/ytdl-org/youtube-dl/blob/f5469da9e6e259c1690c7ef54f1da1c19f65036f/youtube_dl/utils.py#L593) | exhausted | exhausted | yes |
| [youtube-dl-11](https://github.com/ytdl-org/youtube-dl/blob/b568561eba6f4aceb87419e21aba11567c5de7da/youtube_dl/utils.py#L3520) | rejected | rejected | yes |
| [youtube-dl-13](https://github.com/ytdl-org/youtube-dl/blob/6945b9e78f38284eb4e440b7badea2fc60b66c2f/youtube_dl/utils.py#L1866) | exhausted | exhausted | yes |
| [youtube-dl-17](https://github.com/ytdl-org/youtube-dl/blob/4bf22f7a1014c55e3358b5a419945071b152eafc/youtube_dl/utils.py#L2734) | exhausted | pass on 1 | yes |
| [youtube-dl-27](https://github.com/ytdl-org/youtube-dl/blob/d631d5f9f27f93767226192e4288990413fa9dbd/youtube_dl/utils.py#L1977) | exhausted | exhausted | yes |
| [youtube-dl-28](https://github.com/ytdl-org/youtube-dl/blob/bd1512d19649c280197729814766d590ea6c023b/youtube_dl/utils.py#L385) | pass on 1 | pass on 1 | yes |
| [youtube-dl-43](https://github.com/ytdl-org/youtube-dl/blob/cecaaf3f58ad9f544dbb79af1e565d9353fa2b2d/youtube_dl/utils.py#L1089) | exhausted | exhausted | yes |

## Why six new tasks yielded one verified fix

The four earlier development cases came from more-itertools. The policy was refined while examining those failures. It learned to emphasize a false-valued optional parameter, a local helper's default and inserting a guard before a generator consumes input. On the [next six programs](quix-eval.json), the original controller and the contextual policy both solved just GCD. The contextual policy produced five public passes and four independent rejections. Each run used an unchanged Qwen3-4B checkpoint. The previous 0.5B adapter played no part.

| Program | What the evidence shows |
| --- | --- |
| GCD | Both solved the defect on the first generation. Retry logic contributed nothing. |
| Balanced parentheses | The contextual retry copied an example. A general fix depends on the final nesting depth. The two initial replies differed despite matched prompts. |
| Next palindrome | Both produced a candidate that passed the short public case but failed independent checks. Carry across all 9s must work at other lengths. |
| Power set | Neither produced a public pass. The recursive result needs both subsets with and without the first element. |
| Reverse Polish evaluation | Both passed the public example on call one and failed acceptance. Operand order matters for subtraction and division. Neither controller saw that independent failure as retry feedback. |
| Infix conversion | The contextual policy passed the public example and failed independent tests. The implementation needs to push the current operator after handling precedence. |

**A mechanism we could isolate.** Four of those six tasks reached the contextual retry path. For all four, it dropped the full function body and required an entry insertion, even for an incorrect return or a missing update inside a loop. In the [scripted probe](reference-probe.json) we forced one invalid edit and then supplied the same canonical replacement to all three policies. The old policy rejected all four actions at the interface. Default and grounded accepted all four through the sandbox. This checks whether the correct edit is expressible. No model generated those answers. It cannot tell us how many additional problems an unconstrained model would solve.

There is evidence of a policy tailored too closely to the first four cases. The transfer set also changed domain and task difficulty. The control failed five of six too. These observations do not identify a size-only effect or prove statistical overfitting from the scores alone.

## What changed

The opt-in [grounded retry](../../src/repairloop/grounded.py) retains the complete editable region, previous proposal and public feedback, and always allows a local replacement. It can mention the existing optional-argument or local helper information without forcing one action. A conservative check flags some newly added equality checks or returns that quote a public example. It never reads independent tests. The heuristic can miss shortcuts or block legitimate constants. All policies retain the same call limit and terminal independent decision.

The [staged worker](../jobs.md) adds another level of checking for an issue with multiple public failures. It derives the editable function from an exception in a maintainer-approved file, retains intermediate changes in memory, retests earlier behavior and withholds the final diff if integration fails.

## Experiment boundary

We selected 20 [BugsInPy](https://github.com/soarsmu/BugsInPy) historical defects in eight repositories. Each fixture uses pinned buggy and fixed sources and three custom checks. Each suite failed on the buggy excerpt and passed on the fixed excerpt. We verified these 60 red/green comparisons twice. The editable source comes from the pre-fix revision. The issue statements, ranges, helper substitutes and checks were written with access to both revisions. The workload is weighted toward small Python utility functions, with seven from youtube-dl. Neither project-level independence nor production accuracy follows from these tasks.

The new retry code was frozen before running the held-out cases. The training records contain no BugsInPy task ID, source revision or case fingerprint from evaluation. They are public code and may overlap with pretraining. For CPU feasibility we replaced an unfinished all-layer training run with a top-six-layer run while some untuned results were already visible. The completed adapter was selected before its evaluation. We did not tune on the 20 hidden test answers or select a winning checkpoint from several scored adapters. This is an exploratory holdout, with no claim of formal preregistration.

- Grounded policy SHA-256 at evaluation start was `3f1347888ac5c34823bac4e54e6027c06fbe982db883a010821f376b86437516`.
- Generated historical manifest SHA-256 was `9d37d5cea4e08df404bb4c129034f623ed424245edb49bf6fff94322dd033512`.
- Training JSONL SHA-256 was `b366d2f3841e660f43ad163cfc980625586c26ee1634aac4ae73451260331124`.
- PEFT adapter weights SHA-256 was `cef42fd6ccf02bb12808ce16ae0f3ef75a44b2f039dabef21f6ae5a9b90feeda`.
- BF16 adapter GGUF SHA-256 was `fad8c32364967445e88034ff34a200610d17a647aba06d33629c2c062d5d9113`.

The control uses the upstream mini-SWE-agent 3.1.0 `DefaultAgent` with full history in the same constrained local edit adapter as the challenger. We did not compare against the unrestricted shell CLI. Both see the same initial prompt, base snapshot, public failure, independent tests at verification time and audit hashes. Each gets up to **two calls of 128 output tokens**, greedy decoding, seed 421, and a 600-second local HTTP timeout. This differs from the earlier 3-call, 480-token protocol. Do not pool the two benchmarks. CPU scheduling, model loading, cache reuse and concurrent work make timing unreliable. Token counts include unsuccessful generations.

## Adapter experiment

We repurposed the Python split of [HumanEvalPack](https://huggingface.co/datasets/bigcode/humanevalpack) as training data. Of 164 candidates, [128 reference edits](training-selection.json) passed selection, covering six bug categories with 783 checks beyond the chosen public reproductions. The earlier pilot had 17 verified QuixBugs examples. We started from a clean base and did not combine the old and new training sets. The 128 records are verified reference demonstrations, distinct from successful autonomous trajectories.

Qwen2.5-Coder-0.5B-Instruct received one epoch of completion-only LoRA supervision on the last six attention blocks. We trained 135,168 query and value adapter parameters over 128 updates and 4,794 target tokens. Mean loss on the first eight **training** examples went from 1.175396 to 0.457238 and reproduced after reloading on a fresh base. See the [metrics](adapter-training.json) and [four-cell comparison](adapter-ab.json). Qwen3-4B did not receive this adapter.

The untuned student submitted 80 invalid actions across the two policies. The tuned student reached the public sandbox on four distinct tasks under each policy. Of 40 calls, default had 33 invalid proposals, four incomplete runs and three failed tests. Grounded had 33 invalid proposals, three duplicates, two incomplete runs and two failed tests. No student variant passed the public suite on any case. On the relaxed integer converter, the model modified the return line without addressing non-string inputs. A URL join proposal was syntactically incomplete. This supports tracking source matching, execution and verified fixes separately.
