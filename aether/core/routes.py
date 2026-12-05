"""Load and validate per-agent model routing from a JSON file."""
import json
import re
from pathlib import Path

from ..agents.roles import AGENT_ROLES
from ..providers.openai_compatible import OpenAICompatibleProvider
from .config import ConfigError
from .model_router import ModelRouter

FIELDS = {"base_url", "model", "key_env", "free"}
_NAME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,63}$")
_ENV_NAME = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")


def load_routes(path: str, router: ModelRouter, default: str) -> dict[str, str]:
    """Register configured providers and return an agent -> provider map."""
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8-sig"))
    except (OSError, ValueError) as exc:
        raise ConfigError(f"Cannot read routes file {path}: {exc}") from exc
    if not isinstance(data, dict) or set(data) - {"providers", "agents"}:
        raise ConfigError("Routes file must be an object containing only providers and agents.")
    provider_specs = data.get("providers", {})
    agent_specs = data.get("agents", {})
    if not isinstance(provider_specs, dict) or not isinstance(agent_specs, dict):
        raise ConfigError("providers and agents must both be JSON objects.")

    # Validate the complete file before mutating the live router.
    validated = []
    for name, spec in provider_specs.items():
        if not isinstance(name, str) or not _NAME.fullmatch(name):
            raise ConfigError(f"Invalid provider name: {name!r}")
        if name in router.providers:
            raise ConfigError(f"Provider name is already taken: {name}")
        if not isinstance(spec, dict) or set(spec) - FIELDS:
            raise ConfigError(f"{name}: invalid provider fields.")
        if not {"base_url", "model"} <= set(spec):
            raise ConfigError(f"{name}: base_url and model are required.")
        if not isinstance(spec["base_url"], str) or not isinstance(spec["model"], str):
            raise ConfigError(f"{name}: base_url and model must be strings.")
        if not spec["base_url"].strip() or not spec["model"].strip():
            raise ConfigError(f"{name}: base_url and model cannot be blank.")
        key_env = spec.get("key_env")
        if key_env is not None and (not isinstance(key_env, str) or not _ENV_NAME.fullmatch(key_env)):
            raise ConfigError(f"{name}: key_env must be a valid environment variable name.")
        free = spec.get("free", False)
        if not isinstance(free, bool):
            raise ConfigError(f"{name}: free must be true or false.")
        validated.append((name, dict(spec)))

    routes = {agent_id: default for agent_id in AGENT_ROLES}
    for agent, provider in agent_specs.items():
        if not isinstance(agent, str) or agent.upper() not in AGENT_ROLES:
            raise ConfigError(f"Unknown agent in routes file: {agent!r}")
        if not isinstance(provider, str) or not provider.strip():
            raise ConfigError(f"{agent}: provider must be a non-empty string.")
        routes[agent.upper()] = provider

    known = set(router.providers) | {name for name, _ in validated}
    for provider in routes.values():
        if provider not in known:
            raise ConfigError(f"Provider is not registered: {provider}")

    providers = []
    for name, spec in validated:
        try:
            providers.append(OpenAICompatibleProvider(name, settings=router.settings, **spec))
        except (TypeError, ValueError) as exc:
            raise ConfigError(f"{name}: invalid provider configuration: {exc}") from exc
    for provider in providers:
        router.register(provider)
    return routes
