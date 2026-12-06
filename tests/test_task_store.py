import tempfile
import unittest
from pathlib import Path

from aether.memory.task_store import TaskStore


class TaskStoreTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.db_path = str(Path(self.temp_dir.name) / "aether.db")
        self.store = TaskStore(self.db_path)

    def tearDown(self):
        self.temp_dir.cleanup()

    def test_task_lifecycle_and_persistence(self):
        task = self.store.create_task("Research providers", priority=2)
        task_id = task["task_id"]
        self.assertEqual(task["status"], "PENDING")
        task = self.store.assign_task(task_id, "atlas")
        self.assertEqual(task["assigned_agent"], "ATLAS")
        self.assertEqual(task["status"], "ASSIGNED")
        task = self.store.transition(task_id, "RUNNING")
        self.assertEqual(task["status"], "RUNNING")
        task = self.store.transition(task_id, "REVIEW", result="Findings ready")
        self.assertEqual(task["result"], "Findings ready")
        task = self.store.transition(task_id, "COMPLETED")
        self.assertEqual(task["status"], "COMPLETED")
        self.assertEqual(self.store.get_task(task_id)["status"], "COMPLETED")

    def test_invalid_transition_is_rejected(self):
        task = self.store.create_task("Do not skip states")
        with self.assertRaises(ValueError):
            self.store.transition(task["task_id"], "COMPLETED")

    def test_knowledge_is_persisted_and_scoped(self):
        entry = self.store.add_knowledge(
            "Model routing", "Each agent uses its configured provider.",
            namespace="architecture", source_node="NODE_A",
            source_agent="NEXUS", confidence=0.9,
        )
        self.assertEqual(self.store.get_knowledge(entry["knowledge_id"])["content"],
                         "Each agent uses its configured provider.")
        self.assertEqual(len(self.store.list_knowledge(namespace="architecture")), 1)
        self.assertEqual(self.store.list_knowledge(namespace="other"), [])

    def test_expired_knowledge_is_not_returned(self):
        self.store.add_knowledge(
            "Expired note", "This should not appear in retrieval.",
            expires_at="2000-01-01T00:00:00Z",
        )
        self.assertEqual(self.store.list_knowledge(), [])

    def test_invalid_knowledge_expiry_is_rejected(self):
        with self.assertRaisesRegex(ValueError, "ISO timestamp"):
            self.store.add_knowledge(
                "Bad expiry", "Invalid expiry must not be persisted.",
                expires_at="not-a-timestamp",
            )

    def test_knowledge_idempotency_and_conflict_detection(self):
        knowledge_id = "e8d7b98a-41f4-48d1-b1d8-c86fd18f1c1d"
        first = self.store.add_knowledge(
            "Stable fact", "Original content", knowledge_id=knowledge_id
        )
        retry = self.store.add_knowledge(
            "Stable fact", "Original content", knowledge_id=knowledge_id
        )
        self.assertEqual(first["knowledge_id"], retry["knowledge_id"])
        with self.assertRaisesRegex(ValueError, "different content"):
            self.store.add_knowledge(
                "Stable fact", "Changed content", knowledge_id=knowledge_id
            )

    def test_messages_and_artifacts_are_persisted(self):
        task = self.store.create_task("Prepare report")
        task_id = task["task_id"]
        self.store.add_message("ATLAS", "NEXUS", "FINDING", "Evidence collected", task_id)
        self.store.add_artifact(task_id, "findings.txt", "Evidence details")
        self.assertEqual(len(self.store.get_messages(task_id)), 1)
        self.assertEqual(self.store.get_artifacts(task_id)[0]["name"], "findings.txt")

    def test_task_bundle_contains_parent_and_worker_records(self):
        parent = self.store.create_task("Run AETHER objective")
        parent_id = parent["task_id"]
        child = self.store.create_task(
            "Research provider options", parent_task_id=parent_id
        )
        child_id = child["task_id"]
        self.store.add_message("NEXUS", "SWARM", "PLAN", "Plan created", parent_id)
        self.store.add_artifact(parent_id, "plan.json", '{"tasks": []}', "application/json")
        self.store.add_message("ATLAS", "NEXUS", "FINDING", "Research completed", child_id)
        self.store.add_artifact(child_id, "worker-result.md", "Findings", "text/markdown")
        bundle = self.store.get_task_bundle(parent_id)
        self.assertEqual(bundle["task"]["task_id"], parent_id)
        self.assertEqual(bundle["messages"][0]["message_type"], "PLAN")
        self.assertEqual(bundle["artifacts"][0]["name"], "plan.json")
        self.assertEqual(len(bundle["children"]), 1)
        worker = bundle["children"][0]
        self.assertEqual(worker["task_id"], child_id)
        self.assertEqual(worker["messages"][0]["content"], "Research completed")
        self.assertEqual(worker["artifacts"][0]["content"], "Findings")

    def test_missing_task_bundle_returns_none(self):
        self.assertIsNone(self.store.get_task_bundle("missing"))

    def test_missing_task_raises(self):
        with self.assertRaises(KeyError):
            self.store.assign_task("missing", "FORGE")

    def test_blank_task_title_is_rejected(self):
        with self.assertRaises(ValueError):
            self.store.create_task("  ")

    def test_agent_mailbox_claim_and_acknowledgement(self):
        message = self.store.add_message("ATLAS", "NEXUS", "FINDING", "Research is ready")
        message_id = message["message_id"]
        self.assertEqual(len(self.store.get_inbox("nexus")), 1)
        claimed = self.store.claim_message(message_id, "NEXUS")
        self.assertEqual(claimed["status"], "claimed")
        self.assertEqual(self.store.get_inbox("NEXUS"), [])
        self.assertFalse(self.store.complete_message(message_id, "ATLAS"))
        self.assertTrue(self.store.complete_message(message_id, "NEXUS"))
        self.assertEqual(self.store.get_inbox("NEXUS", include_claimed=True), [])

    def test_message_cannot_be_claimed_by_wrong_recipient(self):
        message = self.store.add_message(
            "FORGE", "SENTINEL", "REVIEW_REQUEST", "Please validate this"
        )
        self.assertIsNone(self.store.claim_message(message["message_id"], "ORACLE"))
        self.assertEqual(len(self.store.get_inbox("SENTINEL")), 1)

    def test_claimed_message_can_be_released_for_retry(self):
        message = self.store.add_message(
            "NEXUS", "FORGE", "TASK_ASSIGNMENT", "Implement the parser"
        )
        message_id = message["message_id"]
        self.assertIsNotNone(self.store.claim_message(message_id, "FORGE"))
        self.assertTrue(self.store.release_message(message_id, "FORGE"))
        self.assertEqual(len(self.store.get_inbox("FORGE")), 1)

    def test_remote_task_request_key_is_idempotent(self):
        first = self.store.create_task(
            "Remote work", "Do the work.", 1,
            remote_request_key="dispatch-key-001",
            remote_request_hash="b" * 64,
        )
        second = self.store.create_task(
            "Remote work", "Do the work.", 1,
            remote_request_key="dispatch-key-001",
            remote_request_hash="b" * 64,
        )
        self.assertEqual(first["task_id"], second["task_id"])
        self.assertEqual(len(self.store.list_tasks()), 1)

    def test_remote_task_request_key_rejects_payload_conflicts(self):
        self.store.create_task(
            "Remote work", "Do the work.", 1,
            remote_request_key="dispatch-key-002",
            remote_request_hash="b" * 64,
        )
        with self.assertRaisesRegex(ValueError, "different task payload"):
            self.store.create_task(
                "Other work", "Different payload.", 1,
                remote_request_key="dispatch-key-002",
                remote_request_hash="c" * 64,
            )

    def test_remote_task_claim_is_atomic_and_single_use(self):
        task = self.store.create_task(
            "Remote work", "Do the work.", 1,
            remote_request_key="dispatch-key-003",
            remote_request_hash="d" * 64,
        )
        claimed = self.store.claim_remote_task(task["task_id"], "FORGE")
        self.assertEqual(claimed["status"], "ASSIGNED")
        self.assertEqual(claimed["assigned_agent"], "FORGE")
        self.assertIsNone(self.store.claim_remote_task(task["task_id"], "FORGE"))

    def test_duplicate_relay_message_id_is_idempotent(self):
        message_id = "relay-unique-001"
        first = self.store.add_message(
            "ATLAS", "NEXUS", "FINDING", "First delivery", message_id=message_id
        )
        second = self.store.add_message(
            "ATLAS", "NEXUS", "FINDING", "Duplicate delivery", message_id=message_id
        )
        self.assertTrue(first["inserted"])
        self.assertFalse(second["inserted"])
        inbox = self.store.get_inbox("NEXUS")
        self.assertEqual(len(inbox), 1)
        self.assertEqual(inbox[0]["content"], "First delivery")


if __name__ == "__main__":
    unittest.main()
