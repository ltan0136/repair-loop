"""A loopback-only chat transport and mini-SWE-agent model adapter."""

import http.client
import json
from dataclasses import dataclass

SCHEMA = {
    "type": "object",
    "properties": {"old": {"type": "string"}, "new": {"type": "string"}},
    "required": ["old", "new"],
    "additionalProperties": False,
}


ENTRY_SCHEMA = {
    **SCHEMA,
    "properties": {
        "old": {"type": "string", "enum": ["<entry>"]},
        "new": {"type": "string"},
    },
}


@dataclass(frozen=True)
class LocalChat:
    model: str
    port: int = 8080
    seed: int = 421
    max_tokens: int = 480
    timeout: int = 120

    def __post_init__(self):
        if not 1 <= self.port <= 65535 or self.timeout <= 0 or self.max_tokens <= 0:
            raise ValueError("Expected a valid loopback port and positive timeout and token cap")

    def __call__(self, messages: list[dict], *, entry: bool = False) -> dict:
        body = json.dumps(
            {
                "model": self.model,
                "messages": messages,
                "temperature": 0,
                "seed": self.seed,
                "max_tokens": self.max_tokens,
                "response_format": {
                    "type": "json_schema",
                    "json_schema": {
                        "name": "repair",
                        "strict": True,
                        "schema": ENTRY_SCHEMA if entry else SCHEMA,
                    },
                },
            }
        )
        client = http.client.HTTPConnection("127.0.0.1", self.port, timeout=self.timeout)
        try:
            client.request(
                "POST",
                "/v1/chat/completions",
                body,
                {"Content-Type": "application/json"},
            )
            response = client.getresponse()
            if response.status != 200:
                raise RuntimeError(f"Local chat server returned HTTP {response.status}")
            return json.loads(response.read(1 << 20))
        finally:
            client.close()


class InferenceError(RuntimeError):
    """A transport failure is not a rejected edit."""


class EditModel:
    def __init__(self, chat):
        self.chat = chat
        self.calls: list[dict] = []

    def query(self, messages, **kwargs):
        prompt = [{"role": m["role"], "content": m["content"]} for m in messages]
        try:
            entry = messages[0].get("extra", {}).get("entry", False)
            if entry and isinstance(self.chat, LocalChat):
                answer = self.chat(prompt, entry=True)
            else:
                answer = self.chat(prompt)
            raw = answer["choices"][0]["message"]["content"]
            usage = answer.get("usage") or {}
            if not isinstance(raw, str) or len(raw) > 32768 or not isinstance(usage, dict):
                raise ValueError("Invalid model response")
        except (
            OSError,
            http.client.HTTPException,
            ValueError,
            RuntimeError,
            KeyError,
            IndexError,
            TypeError,
        ) as exc:
            raise InferenceError(type(exc).__name__) from exc
        self.calls.append(
            {
                "messages": prompt,
                "reply": raw,
                "input_tokens": usage.get("prompt_tokens"),
                "output_tokens": usage.get("completion_tokens"),
            }
        )
        return {
            "role": "assistant",
            "content": raw,
            "extra": {"actions": [{"raw": raw}], "cost": 0},
        }

    def format_message(self, **kwargs):
        return kwargs

    def format_observation_messages(self, message, outputs, template_vars):
        return [{"role": "user", "content": outputs[0]["output"]}]

    def serialize(self):
        return {}

    def get_template_vars(self):
        return {}
