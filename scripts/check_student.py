"""Matched greedy repair with a local LoRA adapter disabled and enabled."""

import argparse
import json
import os
from contextlib import nullcontext
from pathlib import Path

from repairloop.evidence import POLICIES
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
    parser.add_argument("--budget", type=int, default=1, choices=range(1, 11))
    parser.add_argument("--policy", choices=POLICIES, default="default")
    parser.add_argument("--audit-dir", type=Path)
    parser.add_argument(
        "--all-disjoint",
        action="store_true",
        help="Score every supplied case, failing on any adapter training ID overlap",
    )
    args = parser.parse_args()
    trained = set(json.loads((args.adapter / "metrics.json").read_bytes())["task_ids"])
    cases = [
        (p.parent.name, Problem.load(p.parent)) for p in sorted(args.cases.glob("*/task.json"))
    ]
    dev = [(name, task) for name, task in cases if args.all_disjoint or task.split == "dev"]
    if (
        not dev
        or len({task.id for _, task in dev}) != len(dev)
        or any(task.id in trained for _, task in dev)
    ):
        parser.error("Need distinct evaluation cases disjoint from adapter training IDs")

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
    detailed = args.budget > 1 or args.policy != "default" or args.audit_dir is not None
    if detailed:
        report.update(budget=args.budget, policy=args.policy, seed=421, grammar=False)
    for name, task in dev:
        audit = (
            (args.audit_dir / f"{name}.py").read_text(encoding="utf-8") if args.audit_dir else None
        )
        pair = {}
        prompts = []
        for label in ("base", "adapter"):
            with model.disable_adapter() if label == "base" else nullcontext():
                trace = repair(task, chat, policy=args.policy, budget=args.budget, audit=audit)
            if trace["status"] not in ("accepted", "rejected", "exhausted"):
                raise RuntimeError(f"{task.id} could not be scored: {trace['status']}")
            call = trace["calls"][0]
            prompts.append(call["messages"])
            pair[label] = {
                "outcome": trace["status"],
                "edit": trace["attempts"][0]["status"],
                "output_tokens": call["output_tokens"],
            }
            if detailed:
                pair[label] = {
                    "outcome": trace["status"],
                    "edits": [a["status"] for a in trace["attempts"]],
                    "output_tokens": sum(c["output_tokens"] for c in trace["calls"]),
                    "case_sha256": task.fingerprint,
                    "audit_sha256": trace.get("audit_sha256"),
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
