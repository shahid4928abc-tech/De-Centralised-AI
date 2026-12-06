import json
import tempfile
import unittest
from pathlib import Path

from aether.core.config import Settings
from aether.core.coordinator import SwarmCoordinator
from aether.memory.task_store import TaskStore
from aether.providers.base import ModelResponse


class FakeRouter:
    def __init__(self):
        self.calls = []

    def generate(self, request, provider_name="ollama"):
        self.calls.append((request.agent_id, request.purpose, provider_name))
        if request.agent_id == "NEXUS" and request.purpose == "planning":
            content = json.dumps({
                "tasks": [
                    {"title": "Research options", "agent": "ATLAS",
                     "prompt": "Compare available options.", "priority": 2},
                    {"title": "Design workflow", "agent": "FORGE",
                     "prompt": "Design a simple workflow.", "priority": 1},
                ]
            })
        elif request.agent_id == "SENTINEL":
            content = "VERDICT: PASS\nNo unsupported claims found in supplied work."
        elif request.agent_id == "ORACLE":
            content = "Consider a simpler alternative and document assumptions."
        elif request.purpose == "synthesis":
            content = "Final synthesized answer."
        else:
            content = f"Result from {request.agent_id}."
        return ModelResponse(
            task_id=request.task_id,
            provider=provider_name,
            model="fake",
            content=content,
        )


class CoordinatorTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.store = TaskStore(str(Path(self.temp_dir.name) / "swarm.db"))
        self.router = FakeRouter()
        self.settings = Settings(max_concurrent_tasks=2, max_retries=0)
        self.coordinator = SwarmCoordinator(
            router=self.router, store=self.store, settings=self.settings
        )

    def tearDown(self):
        self.temp_dir.cleanup()

    def test_full_swarm_lifecycle(self):
        result = self.coordinator.run("Build a safe collaboration workflow")
        self.assertEqual(result["status"], "REVIEW_APPROVED")
        self.assertEqual(len(result["plan"]), 2)
        self.assertIn("Final synthesized answer", result["result"])
        self.assertIn("SENTINEL", [call[0] for call in self.router.calls])
        self.assertIn("ORACLE", [call[0] for call in self.router.calls])
        parent = self.store.get_task(result["task_id"])
        self.assertEqual(parent["status"], "REVIEW_APPROVED")
        for worker in result["workers"]:
            self.assertEqual(
                self.store.get_task(worker["task_id"])["parent_task_id"],
                result["task_id"],
            )
        self.assertEqual(len(self.store.get_artifacts(result["task_id"])), 4)

    def test_worker_roles_are_distinct_from_provider_identity(self):
        self.coordinator.provider_by_agent = {"ATLAS": "manual", "FORGE": "ollama"}
        result = self.coordinator.run("Test role routing")
        self.assertEqual(result["status"], "REVIEW_APPROVED")
        providers = {
            (agent, provider)
            for agent, _, provider in self.router.calls
        }
        self.assertIn(("ATLAS", "manual"), providers)
        self.assertIn(("FORGE", "ollama"), providers)


    def test_sentinel_revision_blocks_completion(self):
        class RevisionRouter(FakeRouter):
            def generate(self, request, provider_name="ollama"):
                if request.agent_id == "SENTINEL":
                    return ModelResponse(
                        task_id=request.task_id, provider=provider_name,
                        model="fake", content="VERDICT: REVISE\nEvidence needs verification."
                    )
                return super().generate(request, provider_name)

        coordinator = SwarmCoordinator(
            router=RevisionRouter(), store=self.store, settings=self.settings
        )
        result = coordinator.run("Check a result that needs more evidence")
        self.assertEqual(result["status"], "NEEDS_REVISION")
        self.assertEqual(self.store.get_task(result["task_id"])["status"], "NEEDS_REVISION")
        for worker in result["workers"]:
            worker_task = self.store.get_task(worker["task_id"])
            self.assertEqual(worker_task["status"], "NEEDS_REVISION")
            self.assertEqual(worker_task["parent_task_id"], result["task_id"])

    def test_empty_objective_is_rejected(self):
        with self.assertRaises(ValueError):
            self.coordinator.run(" ")

    def test_invalid_plan_fails_without_running_workers(self):
        class BadPlanRouter(FakeRouter):
            def generate(self, request, provider_name="ollama"):
                if request.agent_id == "NEXUS" and request.purpose == "planning":
                    return ModelResponse(
                        task_id=request.task_id, provider=provider_name,
                        model="fake", content='{"tasks":[{"agent":"UNKNOWN"}]}'
                    )
                return super().generate(request, provider_name)

        coordinator = SwarmCoordinator(
            router=BadPlanRouter(), store=self.store, settings=self.settings
        )
        with self.assertRaises(Exception):
            coordinator.run("Try an invalid plan")
        self.assertEqual(self.store.list_tasks()[0]["status"], "FAILED")


if __name__ == "__main__":
    unittest.main()
