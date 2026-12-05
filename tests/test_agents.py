import os
import unittest
from unittest.mock import patch

from aether.agents.roles import AGENT_ROLES, get_role
from aether.providers.base import ModelRequest
from aether.providers.openai_api import OpenAIProvider
from aether.providers.anthropic_api import AnthropicProvider
from aether.providers.xai_api import XAIProvider


class AgentAndProviderTests(unittest.TestCase):
    def test_five_roles_are_defined(self):
        self.assertEqual(
            set(AGENT_ROLES),
            {"NEXUS", "ATLAS", "FORGE", "SENTINEL", "ORACLE"},
        )

    def test_role_lookup_is_case_insensitive(self):
        self.assertEqual(get_role("nexus").agent_id, "NEXUS")

    def test_unknown_role_is_rejected(self):
        with self.assertRaises(ValueError):
            get_role("UNKNOWN")

    def test_paid_adapters_are_disabled_by_default(self):
        request = ModelRequest(
            task_id="test",
            agent_id="FORGE",
            purpose="test",
            prompt="Do not send this anywhere.",
        )
        adapters = [
            OpenAIProvider(api_key="test-key", default_model="test-model"),
            AnthropicProvider(api_key="test-key", default_model="test-model"),
            XAIProvider(api_key="test-key", default_model="test-model"),
        ]
        with patch.dict(os.environ, {
            "AETHER_ALLOW_PAID_APIS": "false",
            "AETHER_API_BUDGET_USD": "0",
        }):
            for adapter in adapters:
                with self.subTest(provider=adapter.name):
                    with self.assertRaises(RuntimeError):
                        adapter.generate(request)


if __name__ == "__main__":
    unittest.main()
