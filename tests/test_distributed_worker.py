import json
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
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

    def test_network_bind_requires_tls(self):
        with self.assertRaisesRegex(ValueError, "require TLS"):
            WorkerNode(self.coordinator, TOKEN, "0.0.0.0", 8766)

    def test_remote_http_url_is_rejected_by_client(self):
        with self.assertRaisesRegex(ValueError, "must use HTTPS"):
            RemoteWorkerClient("http://192.168.1.10:8766", TOKEN)


if __name__ == "__main__":
    unittest.main()
