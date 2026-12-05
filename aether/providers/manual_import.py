"""Manual import adapter for contributions from web-based AI accounts."""
from .base import ModelRequest, ModelResponse, ProviderHealth


class ManualImportProvider:
    """Wrap a copied contribution as a normal provider response.

    This supports accounts that do not expose an API integration. It does not
    automate browser sessions or bypass provider access controls.
    """

    name = "manual"

    def generate(self, request: ModelRequest) -> ModelResponse:
        raise RuntimeError(
            "ManualImportProvider cannot generate responses. "
            "Use import_contribution() with text copied by the user."
        )

    def import_contribution(
        self,
        request: ModelRequest,
        content: str,
        source_label: str = "manual",
    ) -> ModelResponse:
        text = content.strip()
        if not text:
            raise ValueError("Contribution content cannot be empty.")

        return ModelResponse(
            task_id=request.task_id,
            provider=self.name,
            model=source_label,
            content=text,
            metadata if False else "success",
        )

    def health_check(self) -> ProviderHealth:
        return ProviderHealth(
            provider=self.name,
            available=True,
            detail="Ready to import user-supplied contributions.",
        )
