"""Opt-in Anthropic Messages API adapter."""
import os

from .base import ModelRequest, ModelResponse, ProviderHealth
from .http_json import ProviderHTTPError, post_json


class AnthropicProvider:
    name = "anthropic"
    endpoint = "https://api.anthropic.com/v1/messages"

    def __init__(self, api_key: str | None = None, default_model: str | None = None):
        self.api_key = api_key if api_key is not None else os.getenv("ANTHROPIC_API_KEY", "")
        self.default_model = default_model or os.getenv("ANTHROPIC_MODEL", "")

    def _check_enabled(self) -> None:
        allowed = os.getenv("AETHER_ALLOW_PAID_APIS", "false").lower() == "true"
        budget = float(os.getenv("AETHER_API_BUDGET_USD", "0"))
        if not allowed or budget <= 0:
            raise RuntimeError(
                "Paid API calls are disabled. Set AETHER_ALLOW_PAID_APIS=true "
                "and configure a positive AETHER_API_BUDGET_USD intentionally."
            )
        if not self.api_key:
            raise RuntimeError("ANTHROPIC_API_KEY is not configured.")

    def generate(self, request: ModelRequest) -> ModelResponse:
        self._check_enabled()
        model = request.model or self.default_model
        if not model:
            raise ValueError("Set ANTHROPIC_MODEL or provide request.model.")
        try:
            result = post_json(
                self.endpoint,
                {
                    "x-api-key": self.api_key,
                    "anthropic-version": "2023-06-01",
                },
                {
                    "model": model,
                    "max_tokens": request.max_tokens,
                    "messages": [{"role": "user", "content": request.prompt}],
                },
                request.timeout_seconds,
            )
            content = "".join(
                block.get("text", "")
                for block in result.get("content", [])
                if block.get("type") == "text"
            )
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
                content="", status="error", error=str(exc)
            )

    def health_check(self) -> ProviderHealth:
        return ProviderHealth(
            provider=self.name,
            available=bool(self.api_key),
            detail="Key configured; a live request is not made by health_check."
            if self.api_key else "ANTHROPIC_API_KEY is missing.",
        )
