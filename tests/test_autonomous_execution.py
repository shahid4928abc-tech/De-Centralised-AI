import json
import tempfile
import unittest
from pathlib import Path

from aether.core.config import Settings
from aether.core.coordinator import CoordinationError, SwarmCoordinator
from aether.memory.task_store import TaskStore
from aether.providers.base import ModelResponse


class ExecutionRouter:
    def __init__(self, fail_purpose=None, help_agent=None):
        self.calls = []
        self.fail_purpose = fail_purpose
        self.help_agent = help_agent

    def generate(self, request, provider_name="ollama"):
        self.calls.append((request.agent_id, request.purpose))
        if request.purpose == self.fail_purpose:
            return ModelResponse(
                task_id=request.task_id, provider=provider_name,
                model="fake", content="", status="error",
                error="simulated provider failure", retryable=False,
            )
        if request.purpose == "assigned_task_execution":
            help_request = None
            if self.help_agent:
                help_request = {
                    "agent": self.help_agent,
                    "question": "Please independently check the proposed approach.",
                }
            content = json.dumps({
                "findings": "Initial findings.",
                "assumptions": "Assumption A.",
                "limitations": "Limited evidence.",
                "help_request": help_request,
            })
        elif request.purpose == "collaboration_help":
            content = "Peer notes: consider the alternative approach."
        elif request.purpose == "collaboration_integrate":
            content = "Integrated findings after peer review."
        else:
            content = "Unexpected test response."
        return ModelResponse(
            task_id=request.task_id, provider=provider_name,
            model="fake", content=content,
        )


class AutonomousExecutionTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.store = TaskStore(str(Path(self.temp_dir.name) / "execution.db"))
        self.settings = Settings(max_retries=0)

    def tearDown(self):
        self.temp_dir.cleanup()

    def make_coordinator(self, fail_purpose=None, help_agent=None):
        router = ExecutionRouter(fail_purpose, help_agent)
        coordinator = SwarmCoordinator(
            router=router, store=self.store, settings=self.settings
        )
        return coordinator, router

    def create_assigned(self, agent="ATLAS"):
        task = self.store.create_task("Research message transport", "Compare local transports.")
        self.store.assign_task(task["task_id"], agent)
        return task

    def test_assigned_worker_executes_and_submits_for_review(self):
        task = self.create_assigned()
        coordinator, _ = self.make_coordinator()
        result = coordinator.execute_assigned_task(task["task_id"], "ATLAS")
        saved = self.store.get_task(task["task_id"])
        self.assertEqual(result["status"], "REVIEW")
        self.assertEqual(saved["status"], "REVIEW")
        self.assertIn("Initial findings.", saved["result"])
        self.assertEqual(self.store.get_artifacts(task["task_id"])[0]["name"], "worker-result.md")
        self.assertEqual(self.store.get_messages(task["task_id"])[0]["message_type"], "FINDING")

    def test_peer_help_round_trip_uses_mailbox_and_second_pass(self):
        task = self.create_assigned("ATLAS")
        coordinator, router = self.make_coordinator(help_agent="FORGE")
        result = coordinator.execute_assigned_task(task["task_id"], "ATLAS")
        self.assertEqual(result["status"], "REVIEW")
        self.assertEqual(result["collaboration"]["helper"], "FORGE")
        self.assertIn("Integrated findings", result["result"])
        self.assertIn(("FORGE", "collaboration_help"), router.calls)
        self.assertIn(("ATLAS", "collaboration_integrate"), router.calls)
        messages = self.store.get_messages(task["task_id"])
        self.assertEqual(
            {m["message_type"] for m in messages},
            {"HELP_REQUEST", "HELP_RESPONSE", "FINDING"},
        )
        self.assertTrue(all(m["status"] == "processed" for m in messages
                            if m["message_type"].startswith("HELP_")))
        artifacts = {a["name"] for a in self.store.get_artifacts(task["task_id"])}
        self.assertIn("peer-help-request.txt", artifacts)
        self.assertIn("peer-help-response.md", artifacts)

    def test_worker_cannot_request_help_from_itself(self):
        task = self.create_assigned("ATLAS")
        coordinator, _ = self.make_coordinator(help_agent="ATLAS")
        with self.assertRaises(CoordinationError):
            coordinator.execute_assigned_task(task["task_id"], "ATLAS")
        self.assertEqual(self.store.get_task(task["task_id"])["status"], "FAILED")

    def test_wrong_agent_cannot_execute_assigned_task(self):
        task = self.create_assigned("FORGE")
        coordinator, _ = self.make_coordinator()
        with self.assertRaises(CoordinationError):
            coordinator.execute_assigned_task(task["task_id"], "ATLAS")
        self.assertEqual(self.store.get_task(task["task_id"])["status"], "ASSIGNED")

    def test_task_can_only_be_claimed_once(self):
        task = self.create_assigned()
        self.assertIsNotNone(self.store.start_assigned_task(task["task_id"], "ATLAS"))
        self.assertIsNone(self.store.start_assigned_task(task["task_id"], "ATLAS"))

    def test_failed_model_call_marks_task_failed(self):
        task = self.create_assigned()
        coordinator, _ = self.make_coordinator(fail_purpose="assigned_task_execution")
        with self.assertRaises(CoordinationError):
            coordinator.execute_assigned_task(task["task_id"], "ATLAS")
        saved = self.store.get_task(task["task_id"])
        self.assertEqual(saved["status"], "FAILED")
        self.assertIn("simulated provider failure", saved["error"])

    def test_only_worker_roles_can_execute_assigned_task(self):
        task = self.create_assigned("SENTINEL")
        coordinator, _ = self.make_coordinator()
        with self.assertRaises(ValueError):
            coordinator.execute_assigned_task(task["task_id"], "SENTINEL")


if __name__ == "__main__":
    unittest.main()
