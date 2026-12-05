import tempfile
import unittest
from pathlib import Path

from aether.core.config import Settings
from aether.core.coordinator import CoordinationError, SwarmCoordinator
from aether.memory.task_store import TaskStore
from aether.providers.base import ModelResponse


class SchedulerRouter:
    def __init__(self, fail_agent=None, review_verdict="VERDICT: PASS"):
        self.fail_agent = fail_agent
        self.review_verdict = review_verdict
        self.calls = []

    def generate(self, request, provider_name="ollama"):
        self.calls.append((request.agent_id, request.purpose))
        if request.agent_id == self.fail_agent:
            return ModelResponse(
                task_id=request.task_id, provider=provider_name,
                model="fake", content="", status="error",
                error="simulated worker error", retryable=False,
            )
        if request.purpose == "assigned_task_execution":
            import json
            content = json.dumps({
                "findings": f"Completed by {request.agent_id}.",
                "assumptions": "",
                "limitations": "",
                "help_request": None,
            })
        elif request.purpose == "task_review":
            content = self.review_verdict + "\nChecked task evidence and requirements."
        else:
            content = "OK"
        return ModelResponse(
            task_id=request.task_id, provider=provider_name,
            model="fake", content=content,
        )


class DownProvider:
    def health_check(self):
        from aether.providers.base import ProviderHealth
        return ProviderHealth(
            provider="ollama", available=False, detail="not reachable"
        )


class DownRouter(SchedulerRouter):
    providers = {"ollama": DownProvider()}

    def health(self):
        return {"ollama": False}


class SchedulerTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.store = TaskStore(str(Path(self.temp_dir.name) / "scheduler.db"))
        self.settings = Settings(max_concurrent_tasks=2, max_retries=0)
        self.router = SchedulerRouter()
        self.coordinator = SwarmCoordinator(
            router=self.router, store=self.store, settings=self.settings
        )

    def tearDown(self):
        self.temp_dir.cleanup()

    def task(self, title, priority=0):
        return self.store.create_task(title, title, priority)

    def test_dependency_blocks_task_until_prerequisite_completed(self):
        first = self.task("Prerequisite", 1)
        second = self.task("Dependent", 9)
        self.store.add_dependency(second["task_id"], first["task_id"])
        scheduled = self.store.schedule_ready_tasks(limit=5)
        self.assertEqual([t["task_id"] for t in scheduled], [first["task_id"]])
        self.assertEqual(self.store.get_task(second["task_id"])["status"], "PENDING")
        self.store.transition(first["task_id"], "RUNNING")
        self.store.transition(first["task_id"], "REVIEW")
        self.store.transition(first["task_id"], "REVIEW_APPROVED")
        self.store.transition(first["task_id"], "COMPLETED")
        scheduled = self.store.schedule_ready_tasks(limit=5)
        self.assertEqual([t["task_id"] for t in scheduled], [second["task_id"]])

    def test_dependency_cycle_is_rejected(self):
        a = self.task("A")
        b = self.task("B")
        c = self.task("C")
        self.store.add_dependency(b["task_id"], a["task_id"])
        self.store.add_dependency(c["task_id"], b["task_id"])
        with self.assertRaises(ValueError):
            self.store.add_dependency(a["task_id"], c["task_id"])

    def test_self_dependency_is_rejected(self):
        a = self.task("A")
        with self.assertRaises(ValueError):
            self.store.add_dependency(a["task_id"], a["task_id"])

    def test_scheduler_balances_and_sentinel_reviews_independent_tasks(self):
        for i in range(4):
            self.task(f"Task {i}", 10 - i)
        result = self.coordinator.run_scheduler(max_tasks=4)
        self.assertEqual(len(result["dispatched"]), 4)
        self.assertEqual(len(result["results"]), 4)
        self.assertEqual(
            {r["status"] for r in result["results"]}, {"REVIEW_APPROVED"}
        )
        assigned = {t["assigned_agent"] for t in result["dispatched"]}
        self.assertEqual(assigned, {"ATLAS", "FORGE"})
        self.assertIn(("SENTINEL", "task_review"), self.router.calls)
        self.assertEqual(self.store.list_tasks("PENDING"), [])

    def test_sentinel_revision_keeps_task_out_of_approved_state(self):
        task = self.task("Needs review")
        self.router.review_verdict = "VERDICT: REVISE"
        result = self.coordinator.run_scheduler(max_tasks=1)
        self.assertEqual(result["results"][0]["status"], "NEEDS_REVISION")
        self.assertEqual(self.store.get_task(task["task_id"])["status"], "NEEDS_REVISION")

    def test_failed_prerequisite_keeps_dependent_pending(self):
        prerequisite = self.task("Prerequisite")
        dependent = self.task("Dependent")
        self.store.add_dependency(dependent["task_id"], prerequisite["task_id"])
        self.router.fail_agent = "ATLAS"
        result = self.coordinator.run_scheduler(max_tasks=5)
        self.assertEqual(len(result["results"]), 1)
        self.assertEqual(self.store.get_task(prerequisite["task_id"])["status"], "FAILED")
        self.assertEqual(self.store.get_task(dependent["task_id"])["status"], "PENDING")
        self.assertEqual(result["blocked"][0]["task_id"], dependent["task_id"])

    def test_scheduler_respects_dispatch_limit(self):
        for i in range(5):
            self.task(f"Task {i}")
        result = self.coordinator.run_scheduler(max_tasks=2)
        self.assertEqual(len(result["dispatched"]), 2)
        self.assertEqual(len(result["ready_remaining"]), 3)
        self.assertTrue(result["limit_reached"])

    def test_scheduler_preflight_does_not_claim_tasks_when_provider_is_down(self):
        task = self.task("Keep pending when Ollama is down")
        coordinator = SwarmCoordinator(
            router=DownRouter(), store=self.store, settings=self.settings
        )
        with self.assertRaises(CoordinationError):
            coordinator.run_scheduler(max_tasks=1)
        self.assertEqual(self.store.get_task(task["task_id"])["status"], "PENDING")

    def test_failed_task_can_be_retried_without_stale_assignment_or_error(self):
        task = self.task("Retry me")
        self.store.transition(task["task_id"], "FAILED", error="offline")
        retried = self.store.retry_failed_task(task["task_id"])
        self.assertEqual(retried["status"], "PENDING")
        self.assertIsNone(retried["assigned_agent"])
        self.assertIsNone(retried["error"])

    def test_task_cannot_add_dependency_after_assignment(self):
        first = self.task("First")
        second = self.task("Second")
        self.store.assign_task(second["task_id"], "ATLAS")
        with self.assertRaises(ValueError):
            self.store.add_dependency(second["task_id"], first["task_id"])


if __name__ == "__main__":
    unittest.main()
