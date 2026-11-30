from __future__ import annotations

from io import BytesIO
import json
import unittest
from urllib.error import HTTPError

from server import (
    UpstreamError,
    call_typesafe,
    validate_payload,
)


class ServerContractTests(unittest.TestCase):
    def setUp(self) -> None:
        self.payload = {
            "state": "A short post and reply",
            "model": "jev-latest",
            "questions": {
                "intent": {
                    "type": "choice",
                    "instructions": "What is the reply doing?",
                    "criteria": {"question": "seeking information", "bait": "trying to provoke"},
                },
                "urgent": {"type": "noul", "instructions": "Is this urgent?"},
            },
        }

    def test_validation_rejects_empty_question_set(self):
        with self.assertRaisesRegex(ValueError, "Select at least one"):
            validate_payload({"state": "hello", "questions": {}})

    def test_validation_rejects_malformed_choice(self):
        payload = {"state": "hello", "questions": {"intent": {"type": "choice", "instructions": "pick"}}}
        with self.assertRaisesRegex(ValueError, "at least two criteria"):
            validate_payload(payload)

    def test_question_keys_cannot_collide_after_trimming(self):
        self.payload["questions"][" intent "] = self.payload["questions"]["urgent"]
        with self.assertRaisesRegex(ValueError, "Question names must be unique"):
            validate_payload(self.payload)

    def test_choice_keys_cannot_collide_after_trimming(self):
        self.payload["questions"]["intent"]["criteria"] = {"yes": "First", " yes ": "Second"}
        with self.assertRaisesRegex(ValueError, "choice names must be unique"):
            validate_payload(self.payload)

    def test_validated_payload_reaches_provider_with_key_only_in_header(self):
        key = "test-key"
        endpoint = "https://example.test/run"
        choice = self.payload["questions"]["intent"]
        payload = {
            **self.payload,
            "model": " jev-latest ",
            "questions": {
                " intent ": {**choice, "criteria": {
                    " question ": " seeking information ",
                    " bait ": " trying to provoke ",
                }},
                "urgent": self.payload["questions"]["urgent"],
            },
        }
        answer = {"model": "jev-1.13.0", "answers": {"urgent": {"type": "noul", "noul": 0.25}}}
        calls = []

        def opener(request, timeout):
            calls.append((request, timeout))
            return BytesIO(json.dumps(answer).encode("utf-8"))

        result = call_typesafe(validate_payload(payload), api_key=key, api_url=endpoint, opener=opener)
        self.assertEqual(result, answer)
        self.assertEqual(len(calls), 1)
        request, timeout = calls[0]
        self.assertEqual(timeout, 45)
        self.assertEqual((request.full_url, request.get_method()), (endpoint, "POST"))
        self.assertEqual(request.get_header("Authorization"), f"Bearer {key}")
        self.assertEqual(request.get_header("Content-type"), "application/json")
        self.assertNotIn(key.encode("utf-8"), request.data)
        self.assertEqual(json.loads(request.data), self.payload)

    def test_call_fails_clearly_without_a_key(self):
        with self.assertRaises(UpstreamError) as raised:
            call_typesafe(self.payload, api_key="")
        self.assertEqual(raised.exception.status, 503)
        self.assertIn("TYPESAFE_API_KEY", raised.exception.message)

    def test_upstream_error_does_not_echo_key(self):
        key = "test-key"

        def opener(*_args, **_kwargs):
            raise HTTPError(
                "https://example.test/run",
                401,
                "unauthorized",
                {},
                BytesIO(b'{"detail":"invalid test-key credential"}'),
            )

        with self.assertRaises(UpstreamError) as raised:
            call_typesafe(self.payload, api_key=key, api_url="https://example.test/run", opener=opener)
        self.assertEqual(raised.exception.status, 401)
        self.assertNotIn(key, raised.exception.message)


if __name__ == "__main__":
    unittest.main()
