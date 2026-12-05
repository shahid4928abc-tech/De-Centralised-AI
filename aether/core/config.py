"""Small environment-based configuration for the local-first MVP."""
import os
from dataclasses import dataclass


@dataclass(frozen=True)
class Settings:
    ollama_base_url: str = "http://127.0.0.1:11434"
    ollama_model: str = "qwen3:4b"
    max_concurrent_tasks: int = 3
    max_retries: int = 2
    api_budget_usd: float = 0.0
    data_dir: str = "./data"

    @classmethod
    def from_env(cls) -> "Settings":
        return cls(
            ollama_base_url=os.getenv(
                "OLLAMA_BASE_URL", "http://127.0.0.1:11434"
            ),
            ollama_model=os.getenv("OLLAMA_MODEL", "qwen3:4b"),
            max_concurrent_tasks=max(
                1, int(os.getenv("AETHER_MAX_CONCURRENT_TASKS", "3"))
            ),
            max_retries=max(0, int(os.getenv("AETHER_MAX_RETRIES", "2"))),
            api_budget_usd=max(0.0, float(os.getenv("AETHER_API_BUDGET_USD", "0"))),
            data_dir=os.getenv("AETHER_DATA_DIR", "./data"),
        )
