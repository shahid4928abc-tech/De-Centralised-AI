"""Common request and response types for all model providers."""
from dataclasses import dataclass, field
from typing import Any, Protocol


@dataclass
class ModelRequest:
    task_id: str
    agent_id: str
    purpose: str
    prompt: str
    model: str | None = None
    max_tokens: int = 2048
    timeout_seconds: int = 120
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass
class ModelResponse:
    task_id: str
    provider: str
    model: str
    content: str
    status: str = "success"
    usage: dict[str, Any] = field(default_factory=dict)
    error: str | None = None
    # True only when sending the same request again is safe and useful.
    retryable: bool = False


@dataclass
class ProviderHealth:
    provider: str
    available: bool
    detail: str = ""


class ModelProvider(Protocol):
    """Contract implemented by each provider adapter."""

    name: str

    def generate(self, request: ModelRequest) -> ModelResponse:
        ...

    def health_check(self) -> ProviderHealth:
        ...
