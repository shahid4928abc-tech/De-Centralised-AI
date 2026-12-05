"""Local Ollama adapter using only Python's standard library."""
import http.client
import json
import urllib.error
import urllib.request

from .base import ModelRequest, ModelResponse, ProviderHealth


class OllamaProvider:
    name = "ollama"

    def __init__(
        self,
        base_url: str = "http://127.0.0.1:11434",
        default_model: str = "qwen3:4b",
    ) -> None:
        self.base_url = base_url.rstrip("/")
        self.default_model = default_model

    def generate(self, request: ModelRequest) -> ModelResponse:
        model = request.model or self.default_model
        payload = {
            "model": model,
            "prompt": request.prompt,
            "stream": False,
            "options": {"num_predict": request.max_tokens},
        }
        body = json.dumps(payload).encode("utf-8")
        http_request = urllib.request.Request(
            f"{self.base_url}/api/generate",
            data=body,
            headers={"Content-Type": "application/json"},
            method="POST",
        )

        def failure(error: str, retryable: bool) -> ModelResponse:
            return ModelResponse(
                task_id=request.task_id, provider=self.name, model=model,
                content="", status="error", error=error, retryable=retryable,
            )

        # Local calls cost nothing, so transient failures are safe to retry.
        try:
            with urllib.request.urlopen(
                http_request, timeout=request.timeout_seconds
            ) as response:
                result = json.loads(response.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            return failure(str(exc), exc.code == 429 or exc.code >= 500)
        except (OSError, http.client.HTTPException) as exc:
            return failure(str(exc), True)
        except ValueError as exc:
            return failure(f"Ollama returned invalid JSON: {exc}", True)

        if not isinstance(result, dict) or not result.get("response", "").strip():
            return failure("Ollama returned an empty response.", True)

        return ModelResponse(
            task_id=request.task_id,
            provider=self.name,
            model=model,
            content=result["response"],
            usage={
                "prompt_eval_count": result.get("prompt_eval_count"),
                "eval_count": result.get("eval_count"),
                "total_duration": result.get("total_duration"),
            },
        )

    def health_check(self) -> ProviderHealth:
        request = urllib.request.Request(f"{self.base_url}/api/tags", method="GET")
        try:
            with urllib.request.urlopen(request, timeout=5) as response:
                response.read()
            return ProviderHealth(
                provider=self.name, available=True, detail="Ollama is reachable."
            )
        except (urllib.error.URLError, TimeoutError) as exc:
            return ProviderHealth(
                provider=self.name, available=False, detail=str(exc)
            )
