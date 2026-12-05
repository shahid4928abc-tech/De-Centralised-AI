"""Load per-agent model routing from a JSON file."""
import json
from pathlib import Path

from ..agents.roles import AGENT_ROLES
from ..providers.openai_compatible import OpenAICompatibleProvider
from .config import ConfigError
from .model_router import ModelRouter

FIELDS = {"base_url", "model", "key_env", "free"}


def load_routes(path: str, router: ModelRouter, default: str) -> dict[str, str]:
    """Register the file's providers and return an agent -> provider map."""
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8-sig"))
        providers = dict(data.get("providers", {}))
        agents = dict(data.get("agents", {}))
    except (OSError, ValueError, TypeError, AttributeError) as exc:
        raise ConfigError(f"Cannot read routes file {path}: {exc}") from exc

    for name, spec in providers.items():
        if name in router.providers:
            raise ConfigError(f"Provider name is already taken: {name}")
        if (
            not isinstance(spec, dict) or set(spec) - FIELDS
            or not {"base_url", "model"} <= set(spec)
            or not isinstance(spec.get("free", False), bool)
        ):
            raise ConfigError(
                f"{name}: needs base_url and model; optional key_env and "
                "free (true/false). Never put an API key in this file."
            )
        router.register(OpenAICompatibleProvider(
            name, settings=router.settings, **spec
        ))

    routes = {agent_id: default for agent_id in AGENT_ROLES}
    for agent, provider in agents.items():
        if agent.upper() not in AGENT_ROLES:
            raise ConfigError(f"Unknown agent in routes file: {agent}")
        routes[agent.upper()] = provider
    for provider in routes.values():
        if provider not in router.providers:
            raise ConfigError(f"Provider is not registered: {provider}")
    return routes
