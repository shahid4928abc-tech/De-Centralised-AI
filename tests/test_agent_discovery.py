import json
import tempfile
import unittest
from pathlib import Path

from aether.core.config import Settings
from aether.core.coordinator import SwarmCoordinator
from aether.memory.task_store import TaskStore
from aether.providers.base import ModelResponse


class DiscoveryRouter:
    def __init__(self, malformed_agent=None):
        self.calls = []
        self.malformed_agent = malformed_agent

    def generate(self, request, provider_name="ollama"):
        self.calls.append((request.agent_id, request.purpose))
        if request.agent_id == self.malformed_agent:
            content = '{"proposals":[{"title":"", "description":"bad"}]}'
        else:
            content = json.dumps({
                "proposals": [{
                    "title": f"{request.agent_id} follow-up",
                    "description": "Perform a bounded investigation and report evidence.",
                    "rationale": "Close a known project gap.",
                    "priority": 5,
                }]
            })
        return ModelResponse(
            task_id=request.task_id, provider=provider_name,
            model="fake", content=content,
        )


class AgentDiscoveryTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.store = TaskStore(str(Path(self.temp_dir.name) / "discovery.db"))
        self.settings = Settings(max_retries=0)

    def tearDown(self):
        self.temp_dir.cleanup()

    def test_each_agent_can_propose_work_for_human_approval(self):
        router = DiscoveryRouter()
        coordinator = SwarmCoordinator(
            router=router, store=self.store, settings=self.settings
        )
        result = coordinator.discover_work("Improve AETHER collaboration")
        self.assertEqual(len(result["proposals"]), 5)
        self.assertEqual(result["failures"], [])
        self.assertEqual(len(router.calls), 5)
        self.assertTrue(all(p["status"] == "PENDING" for p in result["proposals"]))
        self.assertEqual(self.store.list_tasks(), [])

    def test_malformed_agent_proposal_does_not_block_other_agents(self):
        router = DiscoveryRouter(malformed_agent="FORGE")
        coordinator = SwarmCoordinator(
            router=router, store=self.store, settings=self.settings
        )
        result = coordinator.discover_work("Improve AETHER collaboration")
        self.assertEqual(len(result["proposals"]), 4)
        self.assertEqual(len(result["failures"]), 1)
        self.assertEqual(result["failures"][0]["agent"], "FORGE")

    def test_discovery_rejects_empty_objective(self):
        coordinator = SwarmCoordinator(
            router=DiscoveryRouter(), store=self.store, settings=self.settings
        )
        with self.assertRaises(ValueError):
            coordinator.discover_work("  ")

    def test_proposal_approval_creates_task_once(self):
        proposal = self.store.create_proposal(
            "ATLAS", "Research transport", "Compare safe message transports.",
            "AETHER needs remote messaging.", 7,
        )
        task = self.store.approve_proposal(proposal["proposal_id"])
        self.assertEqual(task["status"], "PENDING")
        self.assertEqual(task["assigned_agent"], None)
        saved = self.store.get_proposal(proposal["proposal_id"])
        self.assertEqual(saved["status"], "APPROVED")
        self.assertEqual(saved["task_id"], task["task_id"])
        with self.assertRaises(ValueError):
            self.store.approve_proposal(proposal["proposal_id"])

    def test_rejected_proposal_cannot_be_approved(self):
        proposal = self.store.create_proposal(
            "ORACLE", "Review scope", "Review proposed scope."
        )
        self.store.reject_proposal(proposal["proposal_id"])
        self.assertEqual(self.store.get_proposal(proposal["proposal_id"])["status"], "REJECTED")
        with self.assertRaises(ValueError):
            self.store.approve_proposal(proposal["proposal_id"])


if __name__ == "__main__":
    unittest.main()
