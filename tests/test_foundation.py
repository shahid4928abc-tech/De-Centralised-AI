import unittest

from aether.core.config import Settings
from aether.core.model_router import ModelRouter
from aether.providers.base import ModelRequest, ModelResponse, ProviderHealth
from aether.providers.manual_import import ManualImportProvider


class FakeProvider:
    name = "fake"

    def generate(self, request):
        return ModelResponse(
            task_id=request.task_id,
            provider=self.name,
            model="fake-model",
            content="test response",
        )

    def health_check(self):
        return ProviderHealth(provider=self.name, available=True)


class FoundationTests(unittest.TestCase):
    def setUp(self):
        self.request = ModelRequest(
            task_id="test-1",
            agent_id="NEXUS",
            purpose="test",
            prompt="hello",
        )

    def test_manual_import_wraps_user_content(self):
        provider = ManualImportProvider()
        result = provider.import_contribution(
            self.request, "  Research result  ", "ChatGPT web"
        )
        self.assertEqual(result.content, "Research result")
        self.assertEqual(result.provider, "manual")
        self.assertEqual(result.model, "ChatGPT web")
        self.assertEqual(result.status, "success")

    def test_manual_import_rejects_empty_content(self):
        with self.assertRaises(ValueError):
            ManualImportProvider().import_contribution(self.request, "  ")

    def test_manual_provider_does_not_fake_generation(self):
        with self.assertRaises(RuntimeError):
            ManualImportProvider().generate(self.request)

    def test_router_requires_explicit_registered_provider(self):
        router = ModelRouter(Settings())
        with self.assertRaises(ValueError):
            router.generate(self.request, "not-installed")

    def test_router_can_register_provider(self):
        router = ModelRouter(Settings())
        router.register(FakeProvider())
        result = router.generate(self.request, "fake")
        self.assertEqual(result.content, "test response")
        self.assertEqual(result.provider, "fake")


if __name__ == "__main__":
    unittest.main()
