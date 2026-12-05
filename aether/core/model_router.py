"""Provider registry and conservative model routing."""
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

    def generate(
        self, request: ModelRequest, provider_name: str = "ollama"
    ) -> ModelResponse:
        provider = self.providers.get(provider_name)
        if provider is None:
            raise ValueError(f"Provider is not registered: {provider_name}")
        return provider.generate(request)

    def health(self) -> dict[str, bool]:
        return {
            name: provider.health_check().available
            for name, provider in self.providers.items()
        }
