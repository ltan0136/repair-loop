## Training on verified edits

See the [larger 128-example training and paired evaluation](reproduce-transfer.md) for the repository-disjoint experiment. The original smoke tests are documented below.

The original pilot used the two sources below. A [separate 17-example QuixBugs run](experiments/README.md#student) starts from the original base weights and evaluates all four more-itertools tasks with and without LoRA.

* `python scripts/bootstrap.py cases --out demonstrations.jsonl` derives two supervised examples from the training PRs. Both must turn a failing public case and an independent suite green. Their teacher field begins with `maintainer:`. These records are excluded from the paired agent comparison.
* `repair-loop export runs/pairs --out agent-examples.jsonl` selects only accepted training trajectories. If both policies solved a task, it keeps the shortest successful trajectory, breaking ties by the first sorted trace path. Each row has its own provenance, case fingerprint, prompt and one final assistant completion. Do not concatenate duplicate task IDs.

Only run the exporter on trusted local traces. It checks consistency and the training split but cannot authenticate hand-edited files or detect all secrets. Review the generated JSONL before use. The training and development examples share upstream code and represent a smoke test. Use repository-disjoint held-out tasks for model selection.

### CPU reproduction

Use a separate Python 3.12 environment. The following setup targets Linux x86-64 with CPU bfloat16 support. Download the model during setup or use a previously reviewed local snapshot. No model weight or adapter is included in the repository.

~~~bash
python3 -m venv .venv-train
source .venv-train/bin/activate
python -m pip install torch==2.8.0 --index-url https://download.pytorch.org/whl/cpu
python -m pip install . transformers==4.57.3 peft==0.18.0 datasets==5.0.1 huggingface-hub==0.36.2
hf download Qwen/Qwen2.5-Coder-0.5B-Instruct \
  --revision ea3f2471cf1b1f0db85067f1ef93848e38e88c25 \
  --local-dir .cache/student
HF_HUB_OFFLINE=1 python scripts/train_lora.py demonstrations.jsonl \
  --base .cache/student --out runs/adapter
~~~

The [two-step demonstration run](maintainer-training.json) used both verified upstream edits. The script expects a local Qwen2.5 checkpoint in safetensors format. With seed 421 it fits rank-8 adapters on the attention query and value projections, using AdamW at `2e-4`. Each example is one step. The chat template's prompt tokens must be an exact prefix of the full sequence. Only predictions for the last assistant completion contribute to cross-entropy. Earlier failed edits may appear as context. Sequences over 2,048 tokens are rejected without truncation.

The script saves an adapter, unloads it, loads it again and checks training losses to six decimal places. Review `metrics.json` for the trainable parameter count, step count and per-example loss. This confirms that the training and saving path works. To claim a useful model improvement, compare the same base model with and without the adapter on untouched issues using the same decoding protocol, inference budget and acceptance criteria.

### Reproduce the recorded model example

[agent-example.jsonl](agent-example.jsonl) is a reviewed export from the Qwen3 run on issue 1309. It contains a public failure, an upstream source excerpt under the [more-itertools MIT license](../scripts/fixtures/LICENSE.more-itertools), and a generated edit. The two policies produced the same accepted patch. Only one example survived deduplication. No independent test contents, private repositories or credentials are included.

~~~bash
HF_HUB_OFFLINE=1 python scripts/train_lora.py docs/agent-example.jsonl \
  --base .cache/student --out runs/agent-adapter
~~~

[Recorded training metrics](agent-training.json) are from an independent, one-step run starting at the original student weights. The separate maintainer demonstrations were not used in this run. The student checkpoint SHA-256 was `f9523886352217ded3aeeef552b381af79d568c6d49a4b9e423288cea56b0a44`. Differences across CPU backends can affect loss values.

### Score the student

With the training environment active and the recorded example fitted, run the same student with its adapter disabled and enabled.

~~~bash
HF_HUB_OFFLINE=1 python scripts/check_student.py cases --base .cache/student \
  --adapter runs/agent-adapter --out student-eval.json
~~~

The check refuses overlap between development IDs and training IDs. Each variant gets the same public prompt and a single greedy generation of at most 192 new tokens. The direct Transformers path has no server-side JSON grammar. A malformed response counts as an unsuccessful attempt. Successful edits must pass the same independent tests. Compare the two student variants with one another. The teacher pilot used a different model, token budget, retry protocol and constrained decoder.

See the [development outcomes](student-eval.json). These two tasks were excluded from training but were visible during harness development, so these results only test the integration.
