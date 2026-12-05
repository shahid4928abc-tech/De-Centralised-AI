import json
import os
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from unittest.mock import patch

from aether.core.config import ConfigError, Settings
from aether.core.model_router import ModelRouter
from aether.core.routes import load_routes
from aether.providers.base import ModelRequest
from aether.providers.openai_compatible import OpenAICompatibleProvider

REQUEST = ModelRequest("t", "FORGE", "test", "hi")


class Handler(BaseHTTPRequestHandler):
    def do_POST(self):
        sent = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        body = json.dumps(
            {"choices": [{"message": {"content": sent["model"]}}]}
        ).encode()
        self.send_response(200)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):
        pass


class RouteTests(unittest.TestCase):
    def load(self, data):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "r.json"
            path.write_text(json.dumps(data))
            router = ModelRouter(Settings())
            return router, load_routes(str(path), router, "ollama")

    def test_agents_reach_their_own_model(self):
        server = HTTPServer(("127.0.0.1", 0), Handler)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        url = f"http://127.0.0.1:{server.server_port}/v1"
        with patch.dict(os.environ, {"no_proxy": "127.0.0.1"}):
            router, routes = self.load({
                "providers": {"a": {"base_url": url, "model": "model-a"}},
                "agents": {"forge": "a"},
            })
            self.assertEqual(
                router.generate(REQUEST, routes["FORGE"]).content, "model-a"
            )
        self.assertEqual(routes["ATLAS"], "ollama")

    def test_remote_provider_is_blocked_by_default(self):
        provider = OpenAICompatibleProvider(
            "r", "https://example.invalid/v1", "m", settings=Settings()
        )
        with self.assertRaises(RuntimeError):
            provider.generate(REQUEST)

    def test_bad_files_are_rejected(self):
        url = "https://example.invalid/v1"
        for data in (
            {"agents": {"NOBODY": "ollama"}},
            {"agents": {"FORGE": "missing"}},
            {"providers": {"ollama": {"base_url": url, "model": "m"}}},
            {"providers": {"x": {"base_url": url, "model": "m", "api_key": "k"}}},
            {"providers": {"x": {"base_url": "http://example.invalid", "model": "m"}}},
        ):
            with self.subTest(data=data), self.assertRaises(ConfigError):
                self.load(data)


if __name__ == "__main__":
    unittest.main()
