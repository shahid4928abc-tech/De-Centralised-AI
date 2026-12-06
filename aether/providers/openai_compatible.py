"""Adapter for services exposing an OpenAI-style chat completions API."""
import os
import re
from urllib.parse import urlparse

from ..core.config import ConfigError, Settings
from .base import ModelRequest, ModelResponse, ProviderHealth
from .http_json import ProviderHTTPError, post_json

LOCAL_HOSTS = {"localhost", "127.0.0.1", "::1"}
_ENV_NAME = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")


class OpenAICompatibleProvider:
    def __init__(
        self, name: str, base_url: str, model: str,
        key_env: str | None = None, free: bool = False,
        settings: Settings | None = None,
    ) -> None:
        if not isinstance(name, str) or not name.strip():
            raise ConfigError("Provider name must be a non-empty string.")
        if not isinstance(base_url, str) or not isinstance(model, str) or not model.strip():
            raise ConfigError(f"{name}: base_url and model must be non-empty strings.")
        if not isinstance(free, bool):
            raise ConfigError(f"{name}: free must be true or false.")
        if key_env is not None and (not isinstance(key_env, str) or not _ENV_NAME.fullmatch(key_env)):
            raise ConfigError(f"{name}: key_env must be a valid environment variable name.")
        try:
            url = urlparse(base_url.strip())
            hostname = url.hostname
            _ = url.port
        except ValueError as exc:
            raise ConfigError(f"{name}: invalid base_url: {exc}") from exc
        if (
            url.scheme not in {"http", "https"} or not hostname
            or url.username is not None or url.password is not None
            or url.query or url.fragment
        ):
            raise ConfigError(f"{name}: base_url must be a clean http(s) URL without credentials, query, or fragment.")
        self.is_local = hostname.lower() in LOCAL_HOSTS
        if url.scheme == "http" and not self.is_local:
            raise ConfigError(f"{name}: remote base_url must use https.")
        self.name = name
        self.endpoint = base_url.strip().rstrip("/") + "/chat/completions"
        self.default_model = model.strip()
        self.key_env = key_env
        self.free = free
        self.settings = settings

    def _check_enabled(self) -> None:
        settings = self.settings or Settings.from_env()
        if not (self.is_local or self.free or settings.paid_apis_enabled):
            raise RuntimeError(
                f"{self.name} is a remote API. Set free=true only when the endpoint is verified not to bill, "
                "or explicitly enable paid APIs with a positive budget threshold."
            )
        if self.key_env and not os.getenv(self.key_env):
            raise RuntimeError(f"{self.key_env} is not configured.")

    def generate(self, request: ModelRequest) -> ModelResponse:
        model = request.model or self.default_model

        def failure(error: str, retryable: bool = False) -> ModelResponse:
            return ModelResponse(
                task_id=request.task_id, provider=self.name, model=model,
                content="", status="error", error=error, retryable=retryable,
            )

        try:
            self._check_enabled()
            headers = {"User-Agent": "aether"}
            if self.key_env:
                headers["Authorization"] = f"Bearer {os.environ[self.key_env]}"
            result = post_json(
                self.endpoint, headers,
                {
                    "model": model,
                    "messages": [{"role": "user", "content": request.prompt}],
                    "max_tokens": request.max_tokens,
                },
                request.timeout_seconds,
            )
            choices = result.get("choices")
            if not isinstance(choices, list) or not choices or not isinstance(choices[0], dict):
                return failure("Unexpected response shape from provider.")
            message = choices[0].get("message")
            if not isinstance(message, dict):
                return failure("Unexpected response shape from provider.")
            content = message.get("content")
            if not isinstance(content, str):
                return failure("Provider response content was not text.")
            usage = result.get("usage") or {}
            if not isinstance(usage, dict):
                usage = {}
        except ProviderHTTPError as exc:
            return failure(str(exc), exc.retryable)
        except (KeyError, IndexError, TypeError, ValueError, RuntimeError, OSError) as exc:
            return failure(str(exc) or "Invalid provider response.")
        return ModelResponse(
            task_id=request.task_id, provider=self.name, model=model,
            content=content, usage=usage,
        )

    def health_check(self) -> ProviderHealth:
        ready = not self.key_env or bool(os.getenv(self.key_env))
        return ProviderHealth(
            provider=self.name, available=ready,
            detail="Configured; no live request made."
            if ready else f"{self.key_env} is missing.",
        )
