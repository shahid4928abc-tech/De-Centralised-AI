"""Adapter for any service exposing an OpenAI-style chat completions API."""
import os
from urllib.parse import urlparse

from ..core.config import ConfigError, Settings
from .base import ModelRequest, ModelResponse, ProviderHealth
from .http_json import ProviderHTTPError, post_json

LOCAL_HOSTS = {"localhost", "127.0.0.1", "::1"}


class OpenAICompatibleProvider:
    def __init__(
        self, name: str, base_url: str, model: str,
        key_env: str | None = None, free: bool = False,
        settings: Settings | None = None,
    ) -> None:
        url = urlparse(base_url)
        self.is_local = url.hostname in LOCAL_HOSTS
        if url.scheme not in {"http", "https"} or not url.hostname:
            raise ConfigError(f"{name}: base_url must be an http(s) URL.")
        if url.scheme == "http" and not self.is_local:
            raise ConfigError(f"{name}: remote base_url must use https.")
        if not model:
            raise ConfigError(f"{name}: model is required.")
        self.name = name
        self.endpoint = base_url.rstrip("/") + "/chat/completions"
        self.default_model = model
        self.key_env = key_env
        self.free = free
        self.settings = settings

    def _check_enabled(self) -> None:
        settings = self.settings or Settings.from_env()
        if not (self.is_local or self.free or settings.paid_apis_enabled):
            raise RuntimeError(
                f"{self.name} is a remote API. Mark it \"free\": true only if "
                "it cannot bill you, or enable paid APIs intentionally."
            )
        if self.key_env and not os.getenv(self.key_env):
            raise RuntimeError(f"{self.key_env} is not configured.")

    def generate(self, request: ModelRequest) -> ModelResponse:
        self._check_enabled()
        model = request.model or self.default_model
        headers = {"User-Agent": "aether"}
        if self.key_env:
            headers["Authorization"] = f"Bearer {os.environ[self.key_env]}"

        def failure(error: str, retryable: bool = False) -> ModelResponse:
            return ModelResponse(
                task_id=request.task_id, provider=self.name, model=model,
                content="", status="error", error=error, retryable=retryable,
            )

        try:
            result = post_json(
                self.endpoint, headers,
                {
                    "model": model,
                    "messages": [{"role": "user", "content": request.prompt}],
                    "max_tokens": request.max_tokens,
                },
                request.timeout_seconds,
            )
            content = result["choices"][0]["message"]["content"] or ""
            if not isinstance(content, str):
                return failure("Response content was not text.")
        except ProviderHTTPError as exc:
            return failure(str(exc), exc.retryable)
        except (KeyError, IndexError, TypeError, ValueError):
            return failure("Unexpected response shape from provider.")
        return ModelResponse(
            task_id=request.task_id, provider=self.name, model=model,
            content=content, usage=result.get("usage") or {},
        )

    def health_check(self) -> ProviderHealth:
        ready = not self.key_env or bool(os.getenv(self.key_env))
        return ProviderHealth(
            provider=self.name, available=ready,
            detail="Configured; no live request made."
            if ready else f"{self.key_env} is missing.",
        )
