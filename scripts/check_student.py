"""One greedy attempt per development issue with and without a local LoRA adapter."""

import argparse
import json
import os
from contextlib import nullcontext
from pathlib import Path

from repairloop.problem import Problem


def main():
    os.environ.setdefault("MSWEA_SILENT_STARTUP", "1")
    import torch
    from peft import PeftModel
    from transformers import AutoModelForCausalLM, AutoTokenizer

    from repairloop.loop import repair

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("cases", type=Path)
    parser.add_argument("--base", type=Path, required=True)
    parser.add_argument("--adapter", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    trained = set(json.loads((args.adapter / "metrics.json").read_bytes())["task_ids"])
    tasks = [Problem.load(folder.parent) for folder in sorted(args.cases.glob("*/task.json"))]
    dev = [task for task in tasks if task.split == "dev"]
    if not dev or any(task.id in trained for task in dev):
        parser.error("Need development cases disjoint from adapter training IDs")

    torch.manual_seed(421)
    torch.set_num_threads(6)
    tokenizer = AutoTokenizer.from_pretrained(args.base, local_files_only=True)
    base = AutoModelForCausalLM.from_pretrained(
        args.base,
        dtype=torch.bfloat16,
        use_safetensors=True,
        local_files_only=True,
    )
    model = PeftModel.from_pretrained(base, args.adapter, local_files_only=True).eval()

    @torch.inference_mode()
    def chat(messages):
        ids = tokenizer.apply_chat_template(
            messages,
            tokenize=True,
            add_generation_prompt=True,
            return_tensors="pt",
        )
        tokens = model.generate(
            ids,
            attention_mask=torch.ones_like(ids),
            max_new_tokens=192,
            do_sample=False,
            pad_token_id=tokenizer.eos_token_id,
            temperature=None,
            top_p=None,
            top_k=None,
        )
        answer = tokens[0, ids.size(1) :]
        text = tokenizer.decode(answer, skip_special_tokens=True)
        return {
            "choices": [{"message": {"content": text}}],
            "usage": {"prompt_tokens": ids.size(1), "completion_tokens": answer.numel()},
        }

    report = {"training_ids": sorted(trained), "max_new_tokens": 192, "tasks": {}}
    for task in dev:
        pair = {}
        prompts = []
        for label in ("base", "adapter"):
            with model.disable_adapter() if label == "base" else nullcontext():
                trace = repair(task, chat, policy="default", budget=1)
            if trace["status"] not in ("accepted", "rejected", "exhausted"):
                raise RuntimeError(f"{task.id} could not be scored: {trace['status']}")
            call = trace["calls"][0]
            prompts.append(call["messages"])
            pair[label] = {
                "outcome": trace["status"],
                "edit": trace["attempts"][0]["status"],
                "output_tokens": call["output_tokens"],
            }
            print(task.id, label, pair[label], flush=True)
        if prompts[0] != prompts[1]:
            raise ValueError(f"{task.id}: unequal inputs")
        report["tasks"][task.id] = pair
    with args.out.open("x", encoding="utf-8") as fp:
        json.dump(report, fp, indent=2)
        fp.write("\n")


if __name__ == "__main__":
    main()
