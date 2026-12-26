"""Reproduce a recorded job from its replies and original inputs, without a model."""

import argparse
import hashlib
import json
from pathlib import Path

from repairloop.job import Job, run_job


def compact(result):
    summary = {key: result[key] for key in ("id", "base", "target", "integration_sha256", "status")}
    summary["integration"] = result.get("integration")
    if "format" in result:
        summary["format"] = result["format"]
    summary["stages"] = []
    for stage in result["stages"]:
        row = {
            key: stage[key]
            for key in ("case_sha256", "policy", "budget", "lines", "attempts", "status")
        }
        row["replies"] = [c["reply"] for c in stage["calls"]]
        summary["stages"].append(row)
    return summary


def replay(job, record, *, ruff=None, patch_out=None):
    expected = record["summary"]
    first = expected["stages"][0]
    replies = iter(reply for stage in expected["stages"] for reply in stage["replies"])

    def chat(messages):
        return {"choices": [{"message": {"content": next(replies)}}]}

    params = {"policy": first["policy"], "budget": first["budget"]}
    result = run_job(job, chat, **params, ruff=ruff if "format" in expected else None)
    patch = result.pop("patch", None)
    digest = hashlib.sha256(patch.encode()).hexdigest() if patch else None
    if compact(result) != expected or digest != record["patch_sha256"]:
        raise ValueError("Job inputs, decisions or patch differ from the record")
    receipt = {"status": result["status"], "stages": len(result["stages"]), "patch_sha256": digest}
    if ruff is not None and "format" not in expected and patch is not None:
        replies = iter(reply for stage in expected["stages"] for reply in stage["replies"])
        checked = run_job(job, chat, **params, ruff=ruff)
        if checked["status"] != "accepted" or compact(checked)["stages"] != expected["stages"]:
            raise ValueError("Formatted result failed verification")
        patch = checked["patch"]
        receipt["formatted_patch_sha256"] = hashlib.sha256(patch.encode()).hexdigest()
        receipt["format"] = checked["format"]
    if patch_out is not None:
        if patch is None:
            raise ValueError("No accepted patch")
        with patch_out.open("x", encoding="utf-8") as fp:
            fp.write(patch)
    return receipt


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("job", type=Path)
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument(
        "--record", type=Path, help="Existing live run directory. Review replies before sharing."
    )
    source.add_argument("--replay", type=Path, help="Previously recorded JSON")
    parser.add_argument(
        "--ruff", type=Path, help="Trusted Ruff executable. Replay all checks after formatting"
    )
    parser.add_argument("--patch-out", type=Path, help="New path for the revalidated diff")
    args = parser.parse_args()
    job = Job.load(args.job)
    if args.record:
        result = json.loads((args.record / "job-result.json").read_bytes())
        patch = args.record / "accepted.patch"
        if not result["stages"] or (result["status"] == "accepted") != patch.exists():
            raise ValueError("Incomplete live job")
        first = result["stages"][0]
        record = {
            "model": first["model"],
            "seed": first["seed"],
            "max_tokens": first["max_tokens"],
            "summary": compact(result),
            "patch_sha256": hashlib.sha256(patch.read_bytes()).hexdigest()
            if patch.exists()
            else None,
        }
        replay(job, record, ruff=args.ruff, patch_out=args.patch_out)
        print(json.dumps(record, indent=2))
    else:
        print(
            json.dumps(
                replay(
                    job,
                    json.loads(args.replay.read_bytes()),
                    ruff=args.ruff,
                    patch_out=args.patch_out,
                ),
                indent=2,
            )
        )


if __name__ == "__main__":
    main()
