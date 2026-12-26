"""CPU completion-only LoRA training on an offline Qwen2.5 checkpoint."""

import argparse
import json
from pathlib import Path


def brief(record):
    """Keep the actual public test, source and issue. Never consult the answer."""
    system, user = record["prompt"]
    text = user["content"]
    checks, divider, rest = text.partition("\nFailure:\n")
    _, marker, body = rest.partition("\nSource excerpt from ")
    if not divider or not marker or not checks.startswith("Failing public test:"):
        raise ValueError("Brief mode expects a first-attempt public prompt")
    return {**record, "prompt": [system, {**user, "content": checks + marker + body}]}


def encode(record, tokenizer):
    answer = record["completion"]
    if record["split"] != "train" or len(answer) != 1 or answer[0]["role"] != "assistant":
        raise ValueError("Expected one final assistant target from the training partition")
    prefix = tokenizer.apply_chat_template(
        record["prompt"], tokenize=True, add_generation_prompt=True
    )
    full = tokenizer.apply_chat_template(record["prompt"] + answer, tokenize=True)
    if full[: len(prefix)] != prefix or len(prefix) >= len(full) or not prefix:
        raise ValueError("Cannot isolate the final assistant completion with this chat template")
    if len(full) > 2048:
        raise ValueError("Sequence exceeds the CPU smoke-test limit")
    return full, len(full) - len(prefix)


def main():
    import torch
    from peft import LoraConfig, PeftModel, get_peft_model
    from transformers import AutoModelForCausalLM, AutoTokenizer

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("data", type=Path)
    parser.add_argument("--base", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--epochs", type=int, default=1, choices=range(1, 11))
    parser.add_argument("--threads", type=int, default=6, choices=range(1, 65))
    parser.add_argument("--top-layers", type=int, help="Fit only the last N attention blocks")
    parser.add_argument(
        "--probe-size", type=int, help="Use a fixed prefix of training rows for reload checks"
    )
    parser.add_argument(
        "--brief", action="store_true", help="Omit verbose public tracebacks in training"
    )
    args = parser.parse_args()
    torch.manual_seed(421)
    torch.set_num_threads(args.threads)
    tokenizer = AutoTokenizer.from_pretrained(args.base, local_files_only=True)
    rows = [json.loads(line) for line in args.data.read_text().splitlines() if line.strip()]
    if not rows or len({r["id"] for r in rows}) != len(rows):
        raise ValueError("Provide a nonempty file with distinct task IDs")
    if args.brief:
        rows = [brief(row) for row in rows]
    samples = [encode(row, tokenizer) for row in rows]
    if args.probe_size is not None and not 1 <= args.probe_size <= len(samples):
        parser.error("Probe size must be between one and the training set size")
    probes = samples[: args.probe_size]
    args.out.mkdir(parents=True, exist_ok=False, mode=0o700)

    def load_base():
        return AutoModelForCausalLM.from_pretrained(
            args.base,
            local_files_only=True,
            use_safetensors=True,
            dtype=torch.bfloat16,
        )

    base = load_base()
    depth = base.config.num_hidden_layers
    if args.top_layers is not None and not 1 <= args.top_layers <= depth:
        parser.error("Top layers must be between one and the model depth")
    layers = list(range(depth - args.top_layers, depth)) if args.top_layers else None
    config = LoraConfig(
        layers_to_transform=layers,
        r=8,
        lora_alpha=16,
        target_modules=["q_proj", "v_proj"],
        lora_dropout=0.0,
        task_type="CAUSAL_LM",
    )
    model = get_peft_model(base, config)
    del base
    params = [p for p in model.parameters() if p.requires_grad]
    optimizer = torch.optim.AdamW(params, lr=2e-4)

    def loss(sample):
        tokens, count = sample
        ids = torch.tensor([tokens], dtype=torch.long)
        # Last prompt position predicts the first answer token. No prompt targets.
        logits = model(input_ids=ids, use_cache=False, logits_to_keep=count + 1).logits
        return torch.nn.functional.cross_entropy(logits[0, :-1].float(), ids[0, -count:])

    @torch.no_grad()
    def score():
        model.eval()
        return [round(loss(sample).item(), 6) for sample in probes]

    before = score()
    print(f"Scored {len(probes)} training examples before fitting", flush=True)
    if not args.top_layers:
        model.gradient_checkpointing_enable(gradient_checkpointing_kwargs={"use_reentrant": False})
    model.train()
    for _ in range(args.epochs):
        for step, sample in enumerate(samples, start=1):
            optimizer.zero_grad(set_to_none=True)
            loss(sample).backward()
            torch.nn.utils.clip_grad_norm_(params, 1.0, error_if_nonfinite=True)
            optimizer.step()
            if step == 1 or step % 8 == 0:
                print(f"Updated on {step}/{len(samples)} examples", flush=True)
        print("Completed an epoch", flush=True)
    after = score()
    model.save_pretrained(args.out, safe_serialization=True, save_embedding_layers=False)
    # A fresh base prevents in-memory adapter state from masking a reload failure.
    trainable = sum(p.numel() for p in params)
    del optimizer, params, model
    model = PeftModel.from_pretrained(load_base(), args.out, local_files_only=True)
    reloaded = score()
    if after != reloaded or after == before:
        raise RuntimeError("Expected a changed adapter and matching losses after reload")
    result = {
        "epochs": args.epochs,
        "top_layers": args.top_layers,
        "brief": args.brief,
        "probe_ids": [r["id"] for r in rows[: len(probes)]],
        "seed": 421,
        "threads": args.threads,
        "task_ids": [r["id"] for r in rows],
        "trainable_parameters": trainable,
        "steps": len(rows) * args.epochs,
        "completion_tokens": [n for _, n in samples],
        "train_loss_before": before,
        "train_loss_after": after,
        "reload_match": True,
    }
    (args.out / "metrics.json").write_text(json.dumps(result, indent=2) + "\n")
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
