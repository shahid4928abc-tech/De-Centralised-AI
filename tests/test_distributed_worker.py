import json
import socket
import tempfile
import threading
import urllib.error
import urllib.request
import unittest
import uuid
from pathlib import Path

from aether.core.config import Settings
from aether.core.coordinator import SwarmCoordinator
from aether.distributed.client import RemoteWorkerClient, RemoteWorkerError
from aether.distributed.worker import WorkerNode
from aether.memory.task_store import TaskStore
from aether.providers.base import ModelResponse


TOKEN = "test-worker-token-that-is-at-least-32-characters"


class WorkerRouter:
    def generate(self, request, provider_name="ollama"):
        if request.agent_id == "SENTINEL":
            content = "VERDICT: PASS\nThe task result is present."
        elif request.purpose == "workspace_agent_step":
            content = json.dumps({
                "tool_calls": [],
                "final": "Remote worker completed the requested task.",
            })
        else:
            content = "Unexpected request."
        return ModelResponse(request.task_id, provider_name, "fake", content)


class DistributedWorkerTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        root = Path(self.temp.name)
        self.store = TaskStore(str(root / "data" / "aether.db"))
        settings = Settings(
            data_dir=str(root / "data"),
            workspace_dir=str(root / "workspace"),
            max_retries=0,
        )
        self.coordinator = SwarmCoordinator(
            WorkerRouter(), self.store, settings
        )
        self.node = WorkerNode(
            self.coordinator, TOKEN, "127.0.0.1", 0,
            allow_execution=False,
        )
        self.server = self.node.make_server()
        self.thread = threading.Thread(
            target=self.server.serve_forever, daemon=True
        )
        self.thread.start()
        self.url = f"http://127.0.0.1:{self.server.server_port}"

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=2)
        self.temp.cleanup()

    def test_remote_task_is_executed_and_reviewed(self):
        client = RemoteWorkerClient(self.url, TOKEN)
        self.assertEqual(client.health()["status"], "ok")
        result = client.submit_task(
            "FORGE", "Remote task", "Create a simple result.", 2
        )
        self.assertEqual(result["status"], "REVIEW")
        self.assertEqual(result["sentinel_review"]["status"], "REVIEW_APPROVED")
        self.assertEqual(result["task"]["status"], "REVIEW_APPROVED")

    def test_wrong_token_is_rejected(self):
        client = RemoteWorkerClient(self.url, "wrong-token-that-is-at-least-32-characters")
        with self.assertRaises(RemoteWorkerError):
            client.submit_task("FORGE", "Remote task", "Do work.")

    def test_remote_dispatch_is_idempotent_and_status_can_be_polled(self):
        client = RemoteWorkerClient(self.url, TOKEN)
        request_id = "retry-safe-dispatch-001"
        first = client.submit_task(
            "FORGE", "Remote task", "Create a simple result.", 2, request_id
        )
        second = client.submit_task(
            "FORGE", "Remote task", "Create a simple result.", 2, request_id
        )
        self.assertEqual(first["task_id"], second["task_id"])
        self.assertFalse(first["duplicate"])
        self.assertTrue(second["duplicate"])
        self.assertEqual(len(self.store.list_tasks()), 1)
        status = client.get_task(first["task_id"])
        self.assertEqual(status["task_id"], first["task_id"])
        self.assertEqual(status["status"], "REVIEW_APPROVED")
        self.assertTrue(status["result"])

    def test_reusing_request_id_with_different_payload_is_rejected(self):
        client = RemoteWorkerClient(self.url, TOKEN)
        request_id = "conflicting-dispatch-001"
        client.submit_task("FORGE", "First task", "Do first.", request_id=request_id)
        with self.assertRaisesRegex(RemoteWorkerError, "400"):
            client.submit_task("FORGE", "Different task", "Do something else.", request_id=request_id)

    def test_remote_task_status_requires_authentication(self):
        task = self.store.create_task(
            "Remote status task", remote_request_key="status-auth-001",
            remote_request_hash="a" * 64,
        )
        request = urllib.request.Request(
            self.url + "/v1/tasks/" + task["task_id"], method="GET"
        )
        with self.assertRaises(urllib.error.HTTPError) as caught:
            urllib.request.urlopen(request, timeout=2)
        self.assertEqual(caught.exception.code, 401)

    def test_unauthenticated_request_is_rejected_before_body_is_read(self):
        with socket.create_connection(("127.0.0.1", self.server.server_port), timeout=2) as conn:
            conn.settimeout(2)
            conn.sendall(
                b"POST /v1/tasks HTTP/1.1\r\n"
                b"Host: localhost\r\n"
                b"Content-Length: 100\r\n"
                b"Authorization: Bearer invalid-token\r\n"
                b"Connection: close\r\n\r\n"
            )
            response = conn.recv(1024)
        self.assertIn(b"401 Unauthorized", response)
        self.assertEqual(self.store.list_tasks(), [])

    def test_request_body_must_be_complete(self):
        with socket.create_connection(("127.0.0.1", self.server.server_port), timeout=2) as conn:
            conn.settimeout(2)
            conn.sendall(
                b"POST /v1/tasks HTTP/1.1\r\n"
                b"Host: localhost\r\n"
                b"Content-Length: 100\r\n"
                + ("Authorization: Bearer " + TOKEN + "\r\n").encode("ascii")
                + b"Connection: close\r\n\r\n{}"
            )
            conn.shutdown(socket.SHUT_WR)
            response = conn.recv(1024)
        self.assertIn(b"400 Bad Request", response)
        self.assertEqual(self.store.list_tasks(), [])

    def test_knowledge_can_be_replicated_between_independent_stores(self):
        source = TaskStore(str(Path(self.temp.name) / "source.db"))
        entry = source.add_knowledge(
            subject="Provider-independent routing",
            content="Each agent selects its configured provider explicitly.",
            namespace="architecture",
            project_id="aether",
            source_node="LAPTOP_A",
            source_agent="NEXUS",
            confidence=0.95,
        )
        peer = RemoteWorkerClient(self.url, TOKEN)
        result = peer.sync_knowledge([entry])
        self.assertEqual(result["published"], 1)
        remote = peer.list_knowledge(namespace="architecture")
        self.assertEqual(len(remote), 1)
        self.assertEqual(remote[0]["knowledge_id"], entry["knowledge_id"])
        self.assertEqual(remote[0]["content"], entry["content"])
        self.assertEqual(remote[0]["source_node"], "LAPTOP_A")
        peer.sync_knowledge([entry])
        self.assertEqual(len(peer.list_knowledge(namespace="architecture")), 1)

    def test_bidirectional_knowledge_sync_exchanges_records(self):
        self.store.add_knowledge(
            "Peer record", "Created on the worker node.",
            namespace="shared", source_node="WORKER_B",
        )
        local = TaskStore(str(Path(self.temp.name) / "bidirectional.db"))
        local.add_knowledge(
            "Local record", "Created on the coordinator node.",
            namespace="shared", source_node="COORDINATOR_A",
        )
        peer = RemoteWorkerClient(self.url, TOKEN)
        result = peer.sync_store(local, namespace="shared")
        self.assertEqual(result, {"pushed": 1, "pulled": 2})
        records = local.list_knowledge(namespace="shared")
        self.assertEqual(len(records), 2)
        self.assertEqual(
            {item["subject"] for item in records},
            {"Peer record", "Local record"},
        )
        repeated = peer.sync_store(local, namespace="shared")
        self.assertEqual(repeated["pushed"], 2)
        self.assertEqual(len(local.list_knowledge(namespace="shared")), 2)

    def test_knowledge_can_be_pulled_from_peer_into_local_store(self):
        self.store.add_knowledge(
            subject="Peer finding",
            content="Node B confirmed the storage migration.",
            namespace="research",
            source_node="NODE_B",
            source_agent="ATLAS",
            confidence=0.8,
        )
        local = TaskStore(str(Path(self.temp.name) / "local-replica.db"))
        peer = RemoteWorkerClient(self.url, TOKEN)
        result = peer.pull_knowledge(local, namespace="research")
        self.assertEqual(result["pulled"], 1)
        records = local.list_knowledge(namespace="research")
        self.assertEqual(len(records), 1)
        self.assertEqual(records[0]["source_node"], "NODE_B")
        self.assertEqual(records[0]["source_agent"], "ATLAS")
        self.assertEqual(peer.pull_knowledge(local, namespace="research")["pulled"], 1)
        self.assertEqual(len(local.list_knowledge(namespace="research")), 1)

    def test_knowledge_id_conflict_is_rejected(self):
        source = TaskStore(str(Path(self.temp.name) / "source-conflict.db"))
        entry = source.add_knowledge(
            subject="Stable fact", content="Original content",
            knowledge_id="e8d7b98a-41f4-48d1-b1d8-c86fd18f1c1d",
        )
        peer = RemoteWorkerClient(self.url, TOKEN)
        peer.publish_knowledge(entry)
        changed = dict(entry)
        changed["content"] = "Conflicting content"
        with self.assertRaisesRegex(RemoteWorkerError, "400"):
            peer.publish_knowledge(changed)

    def test_knowledge_query_is_authenticated_and_namespace_scoped(self):
        self.store.add_knowledge(
            "Local fact", "Only available to authenticated callers.",
            namespace="private",
        )
        peer = RemoteWorkerClient(self.url, TOKEN)
        self.assertEqual(len(peer.list_knowledge(namespace="private")), 1)
        stranger = RemoteWorkerClient(
            self.url, "wrong-token-that-is-at-least-32-characters"
        )
        with self.assertRaises(RemoteWorkerError):
            stranger.list_knowledge()

    def test_remote_mailbox_message_can_be_claimed_and_acknowledged(self):
        client = RemoteWorkerClient(self.url, TOKEN)
        sent = client.send_message(
            "NODE_A/NEXUS", "FORGE", "TASK",
            "Review the proposed distributed knowledge protocol.",
        )
        self.assertTrue(sent["inserted"])
        inbox = client.get_inbox("FORGE")
        self.assertEqual(len(inbox), 1)
        self.assertEqual(inbox[0]["message_id"], sent["message_id"])
        claimed = client.claim_message(sent["message_id"], "FORGE")
        self.assertEqual(claimed["status"], "claimed")
        self.assertTrue(client.acknowledge_message(sent["message_id"], "FORGE"))
        self.assertEqual(client.get_inbox("FORGE"), [])

    def test_remote_mailbox_relay_is_idempotent_and_rejects_conflicts(self):
        client = RemoteWorkerClient(self.url, TOKEN)
        message_id = "9d96f4f7-9d72-4db0-b46a-8a6f4b80f8a1"
        first = client.send_message(
            "NODE_A", "ATLAS", "FINDING", "Finding one.", message_id=message_id
        )
        retry = client.send_message(
            "NODE_A", "ATLAS", "FINDING", "Finding one.", message_id=message_id
        )
        self.assertTrue(first["inserted"])
        self.assertFalse(retry["inserted"])
        with self.assertRaisesRegex(RemoteWorkerError, "409"):
            client.send_message(
                "NODE_A", "ATLAS", "FINDING", "Different payload.",
                message_id=message_id,
            )
        self.assertEqual(len(client.get_inbox("ATLAS")), 1)

    def test_remote_mailbox_rejects_unknown_task_reference(self):
        client = RemoteWorkerClient(self.url, TOKEN)
        with self.assertRaisesRegex(RemoteWorkerError, "400"):
            client.send_message(
                "NODE_A", "FORGE", "TASK", "Inspect this task.",
                task_id=str(uuid.uuid4()),
            )

    def test_remote_mailbox_requires_authentication(self):
        client = RemoteWorkerClient(
            self.url, "wrong-token-that-is-at-least-32-characters"
        )
        with self.assertRaises(RemoteWorkerError):
            client.get_inbox("FORGE")

    def test_remote_mailbox_claim_is_recipient_scoped(self):
        client = RemoteWorkerClient(self.url, TOKEN)
        sent = client.send_message("NODE_A", "FORGE", "QUESTION", "Need a review.")
        with self.assertRaisesRegex(RemoteWorkerError, "409"):
            client.claim_message(sent["message_id"], "ATLAS")

    def test_network_bind_requires_tls(self):
        with self.assertRaisesRegex(ValueError, "require TLS"):
            WorkerNode(self.coordinator, TOKEN, "0.0.0.0", 8766)

    def test_remote_http_url_is_rejected_by_client(self):
        with self.assertRaisesRegex(ValueError, "must use HTTPS"):
            RemoteWorkerClient("http://192.168.1.10:8766", TOKEN)


if __name__ == "__main__":
    unittest.main()
