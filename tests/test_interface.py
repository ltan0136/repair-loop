import json
import unittest
from unittest.mock import patch

from test_loop import FAIL, TASK

from repairloop.client import LocalChat
from repairloop.evidence import compare
from repairloop.loop import repair
from scripts.train_lora import encode


class TransportTests(unittest.TestCase):
    def test_loopback_schema(self):
        with patch("repairloop.client.http.client.HTTPConnection") as connection:
            client = connection.return_value
            reply = client.getresponse.return_value
            reply.status = 200
            reply.read.return_value = b'{"choices":[]}'
            result = LocalChat("name", port=17777)([])
            self.assertFalse(result["choices"])
            connection.assert_called_once_with("127.0.0.1", 17777, timeout=120)
            method, path, body, _ = client.request.call_args.args
            self.assertEqual((method, path), ("POST", "/v1/chat/completions"))
            data = json.loads(body)
            self.assertEqual(data["temperature"], 0)
            self.assertEqual(data["response_format"]["type"], "json_schema")
            client.close.assert_called_once()

    def test_no_redirect_or_partial_trial(self):
        with patch("repairloop.client.http.client.HTTPConnection") as connection:
            client = connection.return_value
            client.getresponse.return_value.status = 302
            result = repair(TASK, LocalChat("local"), run=lambda *_: FAIL)
            client.request.assert_called_once()
            self.assertEqual(result["status"], "inference_error")
            self.assertNotIn("patch", result)
            with self.assertRaises(ValueError):
                compare([result])


class Template:
    def apply_chat_template(self, messages, tokenize, add_generation_prompt=False):
        if add_generation_prompt:
            return [1, 2, 3]
        return [1, 2, 3, 4, 5]


class TrainingTests(unittest.TestCase):
    def test_only_completion_tokens_have_labels(self):
        record = {
            "split": "train",
            "prompt": [{"role": "user"}],
            "completion": [{"role": "assistant"}],
        }
        tokens, count = encode(record, Template())
        self.assertEqual(tokens[-count:], [4, 5])
        with self.assertRaises(ValueError):
            encode({**record, "split": "dev"}, Template())

    def test_template_mismatch(self):
        record = {"split": "train", "prompt": [], "completion": [{"role": "assistant"}]}
        with patch.object(Template, "apply_chat_template", side_effect=[[1, 2], [1, 3, 4]]):
            with self.assertRaises(ValueError):
                encode(record, Template())
