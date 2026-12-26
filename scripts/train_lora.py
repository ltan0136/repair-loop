"""CPU smoke test of completion-only LoRA training on an offline Qwen2.5 checkpoint."""

import argparse
import json
from pathlib import Path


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
    args = parser.parse_args()
    torch.manual_seed(421)
    torch.set_num_threads(6)
    tokenizer = AutoTokenizer.from_pretrained(args.base, local_files_only=True)
    rows = [json.loads(line) for line in args.data.read_text().splitlines() if line.strip()]
    if not rows or len({r["id"] for r in rows}) != len(rows):
        raise ValueError("Provide a nonempty file with distinct task IDs")
    samples = [encode(row, tokenizer) for row in rows]
    args.out.mkdir(parents=True, exist_ok=False, mode=0o700)

    def load_base():
        return AutoModelForCausalLM.from_pretrained(
            args.base,
            local_files_only=True,
            use_safetensors=True,
            dtype=torch.bfloat16,
        )

    config = LoraConfig(
        r=8,
        lora_alpha=16,
        target_modules=["q_proj", "v_proj"],
        lora_dropout=0.0,
        task_type="CAUSAL_LM",
    )
    model = get_peft_model(load_base(), config)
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
        return [round(loss(sample).item(), 6) for sample in samples]

    before = score()
    print(f"Scored {len(samples)} training examples before fitting", flush=True)
    model.gradient_checkpointing_enable(gradient_checkpointing_kwargs={"use_reentrant": False})
    model.train()
    for _ in range(args.epochs):
        for sample in samples:
            optimizer.zero_grad(set_to_none=True)
            loss(sample).backward()
            torch.nn.utils.clip_grad_norm_(params, 1.0, error_if_nonfinite=True)
            optimizer.step()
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
