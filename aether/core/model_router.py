"""Provider registry and conservative model routing."""
import json
from pathlib import Path

from .config import Settings
from ..providers.base import ModelProvider, ModelRequest, ModelResponse
from ..providers.manual_import import ManualImportProvider
from ..providers.ollama import OllamaProvider
from ..providers.openai_api import OpenAIProvider
from ..providers.anthropic_api import AnthropicProvider
from ..providers.xai_api import XAIProvider


class ModelRouter:
    """Routes to explicitly selected providers without silent fallback."""

    def __init__(self, settings: Settings | None = None) -> None:
        self.settings = settings or Settings.from_env()
        self.providers: dict[str, ModelProvider] = {
            "ollama": OllamaProvider(
                self.settings.ollama_base_url, self.settings.ollama_model
            ),
            "manual": ManualImportProvider(),
            "openai": OpenAIProvider(settings=self.settings),
            "anthropic": AnthropicProvider(settings=self.settings),
            "xai": XAIProvider(settings=self.settings),
        }

    def register(self, provider: ModelProvider) -> None:
        self.providers[provider.name] = provider

    def _enforce_quality_gate(self, request: ModelRequest, provider_name: str) -> None:
        if not self.settings.require_model_benchmark or provider_name != "ollama":
            return
        if request.purpose.startswith("benchmark_"):
            return
        report_path = Path(self.settings.data_dir) / "benchmarks" / "latest.json"
        if not report_path.is_file():
            raise RuntimeError(
                "Local model blocked: run --benchmark with a complete ChatGPT baseline first, "
                "or use ChatGPT manually and import its contribution."
            )
        try:
            report = json.loads(report_path.read_text(encoding="utf-8"))
            results = report.get("results", [])
            tested_model = report.get("tested_model") or report.get("requested_model") or (
                results[0].get("model") if results else None
            )
        except (OSError, ValueError, AttributeError):
            raise RuntimeError("Local model blocked: benchmark report is invalid.")
        selected_model = request.model or self.settings.ollama_model
        if (
            report.get("provider") != "ollama"
            or tested_model != selected_model
            or report.get("recommendation") != "LOCAL_MODEL_PASSES_THIS_LIMITED_BASELINE"
        ):
            score = report.get("candidate_score")
            total = report.get("total_cases")
            baseline_score = report.get("chatgpt_baseline_score")
            comparison = (
                f" It scored {score}/{total} against the ChatGPT baseline "
                f"{baseline_score}/{total}."
                if isinstance(score, int) and isinstance(total, int)
                and isinstance(baseline_score, int) else ""
            )
            raise RuntimeError(
                f"Local model {selected_model!r} did not pass the configured ChatGPT "
                f"baseline gate.{comparison} Use ChatGPT manually and import the result, "
                "or benchmark this exact model before enabling it."
            )

    def quality_gate_error(self, provider_name: str, model: str | None = None) -> str | None:
        request = ModelRequest(
            task_id="quality-preflight", agent_id="NEXUS",
            purpose="quality_preflight", prompt="", model=model,
        )
        try:
            self._enforce_quality_gate(request, provider_name)
        except RuntimeError as exc:
            return str(exc)
        return None

    def generate(
        self, request: ModelRequest, provider_name: str = "ollama"
    ) -> ModelResponse:
        provider = self.providers.get(provider_name)
        if provider is None:
            raise ValueError(f"Provider is not registered: {provider_name}")
        try:
            self._enforce_quality_gate(request, provider_name)
        except RuntimeError as exc:
            return ModelResponse(
                task_id=request.task_id,
                provider=provider_name,
                model=request.model or self.settings.ollama_model,
                content="",
                status="error",
                error=str(exc),
                retryable=False,
            )
        return provider.generate(request)

    def health(self) -> dict[str, bool]:
        return {
            name: provider.health_check().available
            for name, provider in self.providers.items()
        }
