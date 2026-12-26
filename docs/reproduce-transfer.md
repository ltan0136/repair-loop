# Reproduce the transfer experiment

All paths are relative to this repository. Install the [sandbox tools](../README.md) and the [training environment](training.md#cpu-reproduction) first. Configure a fresh run directory. Network access is needed for pinned inputs and model downloads. The sandbox itself has no external network.

## Diagnose the old policy without generation

~~~bash
mkdir -p runs
python scripts/quix_eval.py --out runs/quix
python scripts/review_pairs.py runs/quix/cases --audit-dir runs/quix/audit \
    --replay docs/experiments/quix-eval.json
python scripts/diagnose_transfer.py runs/quix > runs/probe.json
diff -u docs/experiments/reference-probe.json runs/probe.json
~~~

The probe uses a deliberately malformed first action and the same canonical replacement on call two for each policy. It exercises edit permissions and the three sandbox checks. It measures no model capability.

## Prepare data

~~~bash
python -m pip install pyarrow==27.0.0
python scripts/verified_training.py --out runs/train.jsonl
python scripts/historical.py --out runs/held
~~~

[HumanEvalPack](https://huggingface.co/datasets/bigcode/humanevalpack/tree/9a41762f73a8cb23bb5811b73d5aab164efcf378/python) supplies supervised training examples only. We explicitly repurpose its Python split and do not report performance on it. The [builder](../scripts/verified_training.py) parses literal inputs, deduplicates them and requires at least two distinct failures on the original program. It selects one public reproducer, checks the other inputs independently and requires an exact edit to reconstruct the normalized reference solution. The teacher is the reference program. Review redistributable examples under the upstream licenses before sharing them.

[Historical cases](../scripts/fixtures/historical.json) come from eight repositories indexed by [BugsInPy](https://github.com/soarsmu/BugsInPy). Fetching both revisions allows preflight verification. The generator receives only the issue, public reproducer, failure and pre-fix source range. Fixtures use [hand-written checks and small dependency substitutes](../scripts/historical_specs.py). A localized success can miss a separate requirement elsewhere in the repository. The published manifest records source commit IDs and SHA-256 digests. The generated `verified.json` binds the task and audit inputs to each case.

## Fit one adapter

~~~bash
HF_HUB_OFFLINE=1 OMP_WAIT_POLICY=PASSIVE TOKENIZERS_PARALLELISM=false \
  python scripts/train_lora.py runs/train.jsonl --base .cache/student \
  --out runs/adapter --brief --top-layers 6 --probe-size 8 --epochs 1 --threads 4
~~~

This starts from a fresh Qwen2.5-Coder-0.5B-Instruct checkpoint. The brief training prompt drops only the verbose public traceback. The issue, public test and source remain. Targets cover the final assistant edit only. Fit rank-8 LoRA on query and value projections in the last six attention blocks with AdamW at `2e-4`. Evaluate and recheck reload loss on the same first eight training rows. These losses are diagnostics, separate from held-out repair rates.

## Compare with and without LoRA

Use [llama.cpp b13721](https://github.com/ggml-org/llama.cpp/tree/b13721) converters in a compatible environment with their Python dependencies. Set `LLAMA_CPP` to that checkout.

~~~bash
python "$LLAMA_CPP/convert_hf_to_gguf.py" .cache/student \
  --outfile runs/student-bf16.gguf --outtype bf16
python "$LLAMA_CPP/convert_lora_to_gguf.py" --base .cache/student \
  --outfile runs/adapter-bf16.gguf --outtype bf16 runs/adapter
~~~

Start each server separately. Use the same options for all arms. For the tuned server append `--lora runs/adapter-bf16.gguf`. For the larger model replace the model path with the [hashed Qwen3-4B Q4_K_M checkpoint](experiments/README.md#replay) and omit LoRA.

~~~bash
llama-server -m runs/student-bf16.gguf --host 127.0.0.1 --port 8080 \
  --no-webui --no-mmproj -t 4 -tb 4 --poll 0 --poll-batch 0 -np 1 -c 6144 \
  --cache-ram 256 --no-warmup -b 512 -ub 256 -fa on --jinja
~~~

In the client shell define the function once. Run each invocation with the correct checkpoint loaded. The model label is recorded as supplied. Verify the actual server startup and hashes separately.

~~~bash
run_pair() {
    python scripts/paired.py runs/held/cases --challenger grounded \
      --audit-dir runs/held/audit --model "$1" --out "runs/$2" \
      --budget 2 --max-tokens 128 --timeout 600 &&
    python scripts/review_pairs.py runs/held/cases "runs/$2" \
      --audit-dir runs/held/audit > "runs/$2.json"
}
run_pair Qwen2.5-Coder-0.5B-Instruct-BF16 base
run_pair Qwen2.5-Coder-0.5B-Instruct-BF16-LoRA tuned
run_pair Qwen3-4B-Instruct-2507-Q4_K_M larger
python scripts/adapter_ab.py runs/base runs/tuned runs/train.jsonl runs/adapter/metrics.json
python scripts/action_control.py runs/held runs/larger
~~~

The final command reuses the exact first reply from the default arm, with one action and no model call, to measure differences in how edits are applied. Each live pair alternates execution order and uses the unmodified mini-SWE-agent 3.1.0 `DefaultAgent` for the control in our common restricted environment. The output budget, seed, issue, test fingerprints and first prompt must match. The comparison tool also checks training IDs, revisions and fingerprints against the student runs. Model pretraining contamination cannot be ruled out. Any model server error invalidates a run. Use fresh directories and retain failures. Raw traces and generated source remain private by default.

## Recover an upstream review patch

~~~bash
python scripts/original_patch.py runs/larger/black-17/default/trace.json \
    --out runs/black-review.patch
python scripts/black_gate.py runs/larger/black-17/default/trace.json
~~~

The first command needs an accepted localized trace. It reconstructs the tested candidate and repeats all three checks, removes stubs, restores indentation, validates the pinned source and parses the resulting module. The patch targets the original repository path. The second command requires the wheels described in the [staged job guide](jobs.md). Its exit code is 1 for a locally valid change that fails either upstream check. Never automatically promote the localized patch.
