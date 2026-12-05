import json
import tempfile
import unittest
from pathlib import Path

from aether.core.config import Settings
from aether.core.coordinator import CoordinationError, SwarmCoordinator
from aether.memory.task_store import TaskStore
from aether.providers.base import ModelResponse


class ExecutionRouter:
    def __init__(self, fail=False):
        self.calls = []
        self.fail = fail

    def generate(self, request, provider_name="ollama"):
        self.calls.append((request.agent_id, request.purpose))
        if self.fail:
            return ModelResponse(
                task_id=request.task_id, provider=provider_name,
                model="fake", content="", status="error",
                error="simulated provider failure", retryable=False,
            )
        return ModelResponse(
            task_id=request.task_id, provider=provider_name,
            model="fake", content="Findings and limitations.", 
        )


class AutonomousExecutionTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.store = TaskStore(str(Path(self.temp_dir.name) / "execution.db"))
        self.settings = Settings(max_retries=0)

    def tearDown(self):
        self.temp_dir.cleanup()

    def make_coordinator(self, fail=False):
        return SwarmCoordinator(
            router=ExecutionRouter(fail), store=self.store, settings=self.settings
        )

    def test_assigned_worker_executes_and_submits_for_review(self):
        task = self.store.create_task("Research message transport", "Compare local transports.")
        self.store.assign_task(task["task_id"], "ATLAS")
        result = self.make_coordinator().execute_assigned_task(task["task_id"], "ATLAS")
        saved = self.store.get_task(task["task_id"])
        self.assertEqual(result["status"], "REVIEW")
        self.assertEqual(saved["status"], "REVIEW")
        self.assertEqual(saved["result"], "Findings and limitations.")
        self.assertEqual(self.store.get_artifacts(task["task_id"])[0]["name"], "worker-result.md")
        self.assertEqual(self.store.get_messages(task["task_id"])[0]["message_type"], "FINDING")

    def test_wrong_agent_cannot_execute_assigned_task(self):
        task = self.store.create_task("Build parser", "Implement parser.")
        self.store.assign_task(task["task_id"], "FORGE")
        with self.assertRaises(CoordinationError):
            self.make_coordinator().execute_assigned_task(task["task_id"], "ATLAS")
        self.assertEqual(self.store.get_task(task["task_id"])["status"], "ASSIGNED")

    def test_task_can_only_be_claimed_once(self):
        task = self.store.create_task("Research", "Research.")
        self.store.assign_task(task["task_id"], "ATLAS")
        self.assertIsNotNone(self.store.start_assigned_task(task["task_id"], "ATLAS"))
        self.assertIsNone(self.store.start_assigned_task(task["task_id"], "ATLAS"))

    def test_failed_model_call_marks_task_failed(self):
        task = self.store.create_task("Research", "Research.")
        self.store.assign_task(task["task_id"], "ATLAS")
        with self.assertRaises(CoordinationError):
            self.make_coordinator(fail=True).execute_assigned_task(task["task_id"], "ATLAS")
        saved = self.store.get_task(task["task_id"])
        self.assertEqual(saved["status"], "FAILED")
        self.assertIn("simulated provider failure", saved["error"])

    def test_only_worker_roles_can_execute_assigned_task(self):
        task = self.store.create_task("Review", "Review.")
        self.store.assign_task(task["task_id"], "SENTINEL")
        with self.assertRaises(ValueError):
            self.make_coordinator().execute_assigned_task(task["task_id"], "SENTINEL")


if __name__ == "__main__":
    unittest.main()
