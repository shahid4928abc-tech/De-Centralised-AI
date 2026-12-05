import json
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from aether.core.config import Settings
from aether.core.coordinator import SwarmCoordinator
from aether.core.model_router import ModelRouter
from aether.core.routes import load_routes
from aether.memory.task_store import TaskStore


class SwarmHandler(BaseHTTPRequestHandler):
    def do_POST(self):
        length = int(self.headers.get("Content-Length", "0"))
        payload = json.loads(self.rfile.read(length))
        prompt = payload["messages"][0]["content"]
        agent = prompt.split("You are AETHER agent ", 1)[1].split(" ", 1)[0]
        self.server.seen.append((agent, payload["model"]))

        if agent == "NEXUS" and "Create a concise execution plan" in prompt:
            content = json.dumps({
                "tasks": [
                    {
                        "title": "Research provider options",
                        "agent": "ATLAS",
                        "prompt": "Compare provider options.",
                        "priority": 2,
                    },
                    {
                        "title": "Design routing workflow",
                        "agent": "FORGE",
                        "prompt": "Design the routing workflow.",
                        "priority": 1,
                    },
                ]
            })
        elif agent == "SENTINEL":
            content = "VERDICT: PASS\nThe supplied work is internally consistent."
        elif agent == "ORACLE":
            content = "The design is viable; document provider-specific limits."
        elif agent == "NEXUS":
            content = "AETHER integration smoke test completed successfully."
        else:
            content = f"{agent} completed its assigned work."

        body = json.dumps({
            "choices": [{"message": {"content": content}}],
            "usage": {"prompt_tokens": 1, "completion_tokens": 1},
        }).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *_):
        pass


class SwarmHTTPIntegrationTests(unittest.TestCase):
    def test_full_swarm_uses_each_agents_configured_model(self):
        server = ThreadingHTTPServer(("127.0.0.1", 0), SwarmHandler)
        server.seen = []
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            base_url = f"http://127.0.0.1:{server.server_port}/v1"
            models = {
                "NEXUS": "model-nexus",
                "ATLAS": "model-atlas",
                "FORGE": "model-forge",
                "SENTINEL": "model-sentinel",
                "ORACLE": "model-oracle",
            }
            config = {
                "providers": {
                    f"route-{agent.lower()}": {
                        "base_url": base_url,
                        "model": model,
                    }
                    for agent, model in models.items()
                },
                "agents": {
                    agent: f"route-{agent.lower()}"
                    for agent in models
                },
            }

            with tempfile.TemporaryDirectory() as temp:
                routes_path = Path(temp) / "agents.json"
                routes_path.write_text(json.dumps(config), encoding="utf-8")
                settings = Settings(max_concurrent_tasks=2, max_retries=0)
                router = ModelRouter(settings)
                provider_map = load_routes(
                    str(routes_path), router, default="ollama"
                )
                store = TaskStore(str(Path(temp) / "swarm.db"))
                coordinator = SwarmCoordinator(
                    router=router,
                    store=store,
                    settings=settings,
                    provider_by_agent=provider_map,
                )

                result = coordinator.run(
                    "Exercise the complete AETHER multi-agent workflow."
                )

            self.assertEqual(result["status"], "REVIEW_APPROVED")
            self.assertEqual(len(result["workers"]), 2)
            seen = set(server.seen)
            for agent, model in models.items():
                self.assertIn((agent, model), seen)
            self.assertGreaterEqual(len(server.seen), 6)
        finally:
            server.shutdown()
            server.server_close()
            thread.join(timeout=2)


if __name__ == "__main__":
    unittest.main()
