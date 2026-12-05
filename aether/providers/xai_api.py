"""Opt-in xAI chat-completions adapter."""
import os

from ..core.config import Settings
from .base import ModelRequest, ModelResponse, ProviderHealth
from .http_json import ProviderHTTPError, post_json


class XAIProvider:
    name = "xai"
    endpoint = "https://api.x.ai/v1/chat/completions"

    def __init__(self, api_key: str | None = None, default_model: str | None = None,
                 settings: Settings | None = None):
        self.settings = settings
        self.api_key = api_key if api_key is not None else os.getenv("XAI_API_KEY", "")
        self.default_model = default_model or os.getenv("XAI_MODEL", "")

    def _check_enabled(self) -> None:
        settings = self.settings or Settings.from_env()
        if not settings.paid_apis_enabled:
            raise RuntimeError(
                "Paid API calls are disabled. Set AETHER_ALLOW_PAID_APIS=true "
                "and configure a positive AETHER_API_BUDGET_USD intentionally."
            )
        if not self.api_key:
            raise RuntimeError("XAI_API_KEY is not configured.")

    def generate(self, request: ModelRequest) -> ModelResponse:
        self._check_enabled()
        model = request.model or self.default_model
        if not model:
            raise ValueError("Set XAI_MODEL or provide request.model.")
        try:
            result = post_json(
                self.endpoint,
                {"Authorization": f"Bearer {self.api_key}"},
                {
                    "model": model,
                    "messages": [{"role": "user", "content": request.prompt}],
                    "max_tokens": request.max_tokens,
                },
                request.timeout_seconds,
            )
            choices = result.get("choices", [])
            content = ""
            if choices:
                content = choices[0].get("message", {}).get("content", "") or ""
            return ModelResponse(
                task_id=request.task_id,
                provider=self.name,
                model=model,
                content=content,
                usage=result.get("usage", {}),
            )
        except (ProviderHTTPError, RuntimeError, ValueError) as exc:
            return ModelResponse(
                task_id=request.task_id, provider=self.name, model=model,
                content="", status="error", error=str(exc),
                retryable=getattr(exc, "retryable", False),
            )

    def health_check(self) -> ProviderHealth:
        return ProviderHealth(
            provider=self.name,
            available=bool(self.api_key),
            detail="Key configured; a live request is not made by health_check."
            if self.api_key else "XAI_API_KEY is missing.",
        )
