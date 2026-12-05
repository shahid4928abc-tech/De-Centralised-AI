"""Small environment-based configuration for the local-first MVP."""
import math
import os
from dataclasses import dataclass
from pathlib import Path


class ConfigError(ValueError):
    pass


def load_env_file(path: str = ".env") -> None:
    """Load KEY=VALUE lines; variables already in the environment win."""
    env_file = Path(path)
    if not env_file.is_file():
        return
    for line in env_file.read_text(encoding="utf-8-sig").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in ("'", '"'):
            value = value[1:-1]
        os.environ.setdefault(key.strip(), value)


def _number(name: str, default: str, kind: type, minimum: float):
    raw = os.getenv(name, default).strip() or default
    try:
        value = kind(raw)
    except ValueError as exc:
        raise ConfigError(f"{name} must be a number, got {raw!r}.") from exc
    if not math.isfinite(value) or value < minimum:
        raise ConfigError(f"{name} must be at least {minimum}, got {raw!r}.")
    return value


@dataclass(frozen=True)
class Settings:
    ollama_base_url: str = "http://127.0.0.1:11434"
    ollama_model: str = "qwen3:4b-instruct-2507-q4_K_M"
    max_concurrent_tasks: int = 3
    max_retries: int = 2
    allow_paid_apis: bool = False
    api_budget_usd: float = 0.0
    data_dir: str = "./data"
    workspace_dir: str = "./workspace"
    require_model_benchmark: bool = False
    sandbox_backend: str = "none"
    wsl_distro: str = "Ubuntu"
    wsl_user: str = "root"

    @property
    def database_path(self) -> str:
        return str(Path(self.data_dir) / "aether.db")

    @property
    def paid_apis_enabled(self) -> bool:
        return self.allow_paid_apis and self.api_budget_usd > 0

    @classmethod
    def from_env(cls) -> "Settings":
        return cls(
            ollama_base_url=os.getenv("OLLAMA_BASE_URL", "http://127.0.0.1:11434"),
            ollama_model=os.getenv("OLLAMA_MODEL", "qwen3:4b-instruct-2507-q4_K_M"),
            max_concurrent_tasks=_number("AETHER_MAX_CONCURRENT_TASKS", "3", int, 1),
            max_retries=_number("AETHER_MAX_RETRIES", "2", int, 0),
            allow_paid_apis=os.getenv("AETHER_ALLOW_PAID_APIS", "false").strip().lower() == "true",
            api_budget_usd=_number("AETHER_API_BUDGET_USD", "0", float, 0),
            data_dir=os.getenv("AETHER_DATA_DIR", "./data"),
            workspace_dir=os.getenv("AETHER_WORKSPACE_DIR", "./workspace"),
            require_model_benchmark=os.getenv(
                "AETHER_REQUIRE_MODEL_BENCHMARK", "false"
            ).strip().lower() == "true",
            sandbox_backend=os.getenv("AETHER_SANDBOX_BACKEND", "none").strip().lower(),
            wsl_distro=os.getenv("AETHER_WSL_DISTRO", "Ubuntu").strip(),
            wsl_user=os.getenv("AETHER_WSL_USER", "root").strip(),
        )
