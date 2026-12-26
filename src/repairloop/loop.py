"""A public repair loop followed by one independent decision."""

import hashlib
import time

from minisweagent.agents.default import DefaultAgent
from minisweagent.exceptions import Submitted

from .adaptive import AdaptiveAgent, ContextualAgent, apply_edit
from .client import EditModel, InferenceError
from .grounded import GroundedAgent, copies_example
from .problem import Problem
from .sandbox import Check, run_check

SYSTEM = """You fix bugs in Python libraries. Return a JSON object with two strings.
old is a unique substring copied EXACTLY from the source excerpt. Prefer a short expression.
new is the corrected Python that will replace old once. Preserve indentation for multiline changes.
Make the smallest correct fix. Do not change the tests. Always edit the original code."""


class RecoveryAgent(DefaultAgent):
    """Replan from the original source and the latest public failure."""

    def query(self):
        if self.n_calls and self.n_calls < self.config.step_limit:
            first, task = self.messages[:2]
            latest = self.messages[-1]["content"]
            problem = self.env.problem
            options = "\n".join(problem.suggested_lines())
            if self.n_calls == 1:
                advice = (
                    "Use one exact statement from the list as old. Fix the earliest wrong "
                    "decision. To add a guard, insert it before the first affected statement "
                    "and keep that statement in new. Preserve indentation after newlines."
                )
            else:
                advice = (
                    f"Last rejected edit: {self.messages[-2]['content'][:500]}\n"
                    "Switch to a different location or a smaller expression. Check optional "
                    "inputs, boundary cases and the order of operations before editing."
                )
            prompt = (
                f"Original source:\n{problem.excerpt}\nPublic test:\n{problem.public}\n"
                f"Latest public feedback:\n{latest[-900:]}\n"
                f"Candidate statements from the original source:\n{options}\n"
                f"Required behavior: {problem.issue}\n{advice}"
            )
            self.messages = [first, {**task, "content": prompt}]
        return super().query()


def finish(status: str):
    raise Submitted(
        {
            "role": "exit",
            "content": "",
            "extra": {"exit_status": status, "submission": ""},
        }
    )


class PublicEnvironment:
    def __init__(self, problem: Problem, baseline: Check, policy: str, run):
        self.problem = problem
        self.baseline = baseline
        self.policy = policy
        self.entry = False
        self.run = run
        self.candidate: str | None = None
        self.seen: set[str] = set()
        self.attempts: list[dict] = []

    def execute(self, action):
        entry = {}
        self.attempts.append(entry)
        try:
            if self.policy in ("adaptive", "contextual", "grounded"):
                source, entry["operation"] = apply_edit(
                    self.problem, action["raw"], allow_entry=self.entry
                )
            else:
                source = self.problem.apply(action["raw"])
        except (ValueError, RecursionError) as exc:
            entry["status"] = "invalid"
            return {
                "output": f"Invalid edit: {exc}. Retry with a unique substring of the original source."
            }
        digest = hashlib.sha256(source.encode()).hexdigest()
        entry["sha256"] = digest
        if self.policy != "default" and digest in self.seen:
            entry["status"] = "duplicate"
            return {"output": "Already tried this change. It failed. Use a different edit."}
        self.seen.add(digest)
        files = {**self.problem.files, self.problem.target: source}
        check = self.run(files, self.problem.public)
        entry.update(check.summary())
        if check.status == "pass":
            if check.tests != self.baseline.tests:
                finish("invalid_public_suite")
            if self.policy == "grounded" and copies_example(self.problem, source):
                entry["status"] = "shortcut"
                return {
                    "output": "Public check passed, but a new comparison or return copies a test literal. Fix the general behavior."
                }
            self.candidate = source
            finish("candidate")
        if check.status == "timeout":
            return {"output": "Public test timed out. Check termination and lazy iteration."}
        return {"output": f"Public test did not pass. Fix the original code.\n{check.detail}"}

    def serialize(self):
        return {}

    def get_template_vars(self):
        return {}


def repair(
    problem: Problem, chat, *, policy="recover", budget=3, run=run_check, audit: str | None = None
) -> dict:
    if (
        policy not in ("default", "recover", "adaptive", "contextual", "grounded")
        or not 1 <= budget <= 10
    ):
        raise ValueError(
            "Expected default, recover, adaptive, contextual or grounded and a budget of 1 to 10 calls"
        )
    start = time.monotonic()
    model = EditModel(chat)
    trace = {
        "schema": 1,
        "id": problem.id,
        "split": problem.split,
        "base": problem.base,
        "case_sha256": problem.fingerprint,
        "policy": policy,
        "budget": budget,
        "model": getattr(chat, "model", "replay"),
        "seed": getattr(chat, "seed", None),
        "calls": model.calls,
        "attempts": [],
    }

    if hasattr(chat, "max_tokens"):
        trace["max_tokens"] = chat.max_tokens
    if audit is not None:
        trace["audit_sha256"] = hashlib.sha256(audit.encode()).hexdigest()

    def done(status):
        trace["status"] = status
        trace["seconds"] = round(time.monotonic() - start, 3)
        return trace

    public = run(problem.files, problem.public)
    trace["public_base"] = public.summary()
    if public.status != "fail":
        if public.status != "pass":
            trace["diagnostic"] = public.detail
        return done("not_reproduced" if public.status == "pass" else "public_unavailable")

    env = PublicEnvironment(problem, public, policy, run)
    trace["attempts"] = env.attempts
    agent_type = {
        "recover": RecoveryAgent,
        "default": DefaultAgent,
        "adaptive": AdaptiveAgent,
        "contextual": ContextualAgent,
        "grounded": GroundedAgent,
    }[policy]
    agent = agent_type(
        model,
        env,
        system_template=SYSTEM,
        instance_template="{{ task }}",
        step_limit=budget,
        cost_limit=0,
        context={"context_class": "full"},
    )
    try:
        outcome = agent.run(task=problem.prompt(public.detail))
    except InferenceError as exc:
        trace["diagnostic"] = f"Local chat request failed ({exc})"
        return done("inference_error")
    if env.candidate is None:
        return done(
            "exhausted" if outcome["exit_status"] == "LimitsExceeded" else outcome["exit_status"]
        )

    # No route back to agent.run from here. Only aggregate verdicts enter the trace.
    selected = {**problem.files, problem.target: env.candidate}
    for label, suite in (("accept", problem.accept), ("audit", audit)):
        if suite is None:
            continue
        original = run(problem.files, suite)
        trace[f"{label}_base"] = original.summary()
        if original.status != "fail":
            return done("acceptance_invalid")
        verdict = run(selected, suite)
        trace[f"{label}_candidate"] = verdict.summary()
        if verdict.status not in ("pass", "fail") or original.tests != verdict.tests:
            return done("acceptance_invalid")
        if verdict.status == "fail":
            return done("rejected")
    trace["patch"] = problem.patch(env.candidate)
    return done("accepted")
