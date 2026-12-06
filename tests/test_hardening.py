import io
import json
import os
import tempfile
import unittest
import urllib.error
from pathlib import Path
from unittest.mock import patch

from aether.core.config import ConfigError, Settings, load_env_file
from aether.core.coordinator import (
    CoordinationError, SwarmCoordinator, review_approved,
)
from aether.memory.task_store import TaskStore
from aether.providers.base import ModelRequest, ModelResponse
from aether.providers.http_json import (
    MAX_ERROR_BYTES, MAX_RESPONSE_BYTES, ProviderHTTPError, post_json,
)
from aether.providers.ollama import OllamaProvider
from test_coordinator import FakeRouter


class VerdictTests(unittest.TestCase):
    def test_pass_must_be_the_first_line(self):
        for text in ("VERDICT: PASS\nok", "**VERDICT: PASS**", "\nverdict: pass."):
            self.assertTrue(review_approved(text), text)
        for text in (
            "", "VERDICT: REVISE\nI would give VERDICT: PASS after tests.",
            "I cannot say VERDICT: PASS", "VERDICT: PASS is not justified",
        ):
            self.assertFalse(review_approved(text), text)


class CoordinatorHardeningTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.store = TaskStore(str(Path(temp.name) / "a.db"))

    def test_failed_synthesis_leaves_no_task_in_review(self):
        class Router(FakeRouter):
            def generate(self, request, provider_name="ollama"):
                if request.purpose == "synthesis":
                    return ModelResponse(request.task_id, "x", "x", "",
                                         status="error", error="boom")
                return super().generate(request, provider_name)

        coordinator = SwarmCoordinator(Router(), self.store, Settings())
        with self.assertRaises(CoordinationError):
            coordinator.run("objective")
        self.assertEqual(
            sorted(t["status"] for t in self.store.list_tasks()),
            ["FAILED", "NEEDS_REVISION", "NEEDS_REVISION"],
        )

    def _attempts(self, retryable):
        calls, delays = [], []

        class Router:
            def generate(self, request, provider_name):
                calls.append(1)
                return ModelResponse(request.task_id, "x", "x", "",
                                     status="error", retryable=retryable)

        coordinator = SwarmCoordinator(
            Router(), self.store, Settings(max_retries=2), sleep=delays.append
        )
        with self.assertRaises(CoordinationError):
            coordinator.run("objective")
        return len(calls), delays

    def test_permanent_errors_are_not_retried(self):
        self.assertEqual(self._attempts(False), (1, []))

    def test_transient_errors_back_off(self):
        count, delays = self._attempts(True)
        self.assertEqual(count, 3)
        self.assertEqual(len(delays), 2)
        self.assertLess(delays[0], delays[1])


class ProviderErrorTests(unittest.TestCase):
    def _post_error(self, error):
        with patch("urllib.request.urlopen", side_effect=error):
            with self.assertRaises(ProviderHTTPError) as caught:
                post_json("https://example.invalid", {}, {}, 1)
        return caught.exception.retryable

    def test_only_rejected_cloud_requests_are_retryable(self):
        def status(code):
            return urllib.error.HTTPError("u", code, "m", {}, io.BytesIO(b""))

        self.assertTrue(self._post_error(status(429)))
        self.assertFalse(self._post_error(status(401)))
        self.assertFalse(self._post_error(TimeoutError()))

    def test_oversized_provider_responses_are_rejected(self):
        class Response(io.BytesIO):
            headers = {"Content-Length": str(MAX_RESPONSE_BYTES + 1)}

        with patch("urllib.request.urlopen", return_value=Response(b"{}")):
            with self.assertRaisesRegex(ProviderHTTPError, "size limit"):
                post_json("https://example.invalid", {}, {}, 1)

    def test_streamed_provider_responses_are_also_bounded(self):
        class Response(io.BytesIO):
            headers = {}

        body = b"x" * (MAX_RESPONSE_BYTES + 1)
        with patch("urllib.request.urlopen", return_value=Response(body)):
            with self.assertRaisesRegex(ProviderHTTPError, "size limit"):
                post_json("https://example.invalid", {}, {}, 1)

    def test_http_error_body_is_bounded(self):
        error = urllib.error.HTTPError(
            "u", 500, "m", {}, io.BytesIO(b"x" * (MAX_ERROR_BYTES * 10))
        )
        with patch("urllib.request.urlopen", side_effect=error):
            with self.assertRaises(ProviderHTTPError) as caught:
                post_json("https://example.invalid", {}, {}, 1)
        self.assertLessEqual(len(str(caught.exception)), MAX_ERROR_BYTES + 20)

    def test_ollama_connection_reset_is_retryable(self):
        with patch("urllib.request.urlopen", side_effect=ConnectionResetError()):
            response = OllamaProvider().generate(
                ModelRequest("t", "NEXUS", "p", "hi")
            )
        self.assertEqual(response.status, "error")
        self.assertTrue(response.retryable)

    def test_ollama_health_requires_the_selected_model(self):
        provider = OllamaProvider(default_model="qwen3:4b-instruct-2507-q4_K_M")
        payload = {"models": [{"name": "qwen3:4b-instruct-2507-q4_K_M"}]}
        with patch("urllib.request.urlopen", return_value=io.BytesIO(
            json.dumps(payload).encode("utf-8")
        )):
            self.assertTrue(provider.health_check().available)

        with patch("urllib.request.urlopen", return_value=io.BytesIO(
            json.dumps({"models": []}).encode("utf-8")
        )):
            health = provider.health_check()
        self.assertFalse(health.available)
        self.assertIn("ollama pull qwen3:4b-instruct-2507-q4_K_M", health.detail)


class ConfigTests(unittest.TestCase):
    def test_default_model_is_non_thinking_qwen_instruct(self):
        self.assertEqual(
            Settings().ollama_model,
            "qwen3:4b-instruct-2507-q4_K_M",
        )

    def test_bad_values_name_the_variable(self):
        for value in ("abc", "-1", "nan"):
            with patch.dict(os.environ, {"AETHER_API_BUDGET_USD": value}):
                with self.assertRaisesRegex(ConfigError, "AETHER_API_BUDGET_USD"):
                    Settings.from_env()

    def test_env_file_loads_without_overriding(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / ".env"
            path.write_text('# c\nA_NEW="one"\nA_SET=file\n')
            with patch.dict(os.environ, {"A_SET": "shell"}):
                os.environ.pop("A_NEW", None)
                load_env_file(str(path))
                self.assertEqual(os.environ["A_NEW"], "one")
                self.assertEqual(os.environ["A_SET"], "shell")


if __name__ == "__main__":
    unittest.main()
