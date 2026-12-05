"""Authenticated AETHER worker node for remote task execution."""
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import hmac
import ipaddress
import json
import ssl
import threading


class WorkerNodeError(RuntimeError):
    pass


class WorkerNode:
    def __init__(
        self, coordinator, token: str, host: str = "127.0.0.1",
        port: int = 8766, allow_execution: bool = False,
        certfile: str | None = None, keyfile: str | None = None,
        max_concurrent: int = 2,
    ):
        if not isinstance(token, str) or len(token) < 32:
            raise ValueError("AETHER_WORKER_TOKEN must contain at least 32 characters.")
        try:
            loopback = host.lower() == "localhost" or ipaddress.ip_address(host).is_loopback
        except ValueError:
            loopback = False
        if not loopback and not (certfile and keyfile):
            raise ValueError("Non-loopback worker nodes require TLS certificate and key.")
        self.coordinator = coordinator
        self.token = token
        self.host = host
        self.port = int(port)
        self.allow_execution = bool(allow_execution)
        self.certfile = certfile
        self.keyfile = keyfile
        self.slots = threading.BoundedSemaphore(max(1, min(int(max_concurrent), 8)))

    def make_server(self):
        node = self

        class Handler(BaseHTTPRequestHandler):
            server_version = "AETHER-Worker"
            sys_version = ""

            def _send(self, status, payload):
                body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
                self.send_response(status)
                self.send_header("Content-Type", "application/json; charset=utf-8")
                self.send_header("Content-Length", str(len(body)))
                self.send_header("Cache-Control", "no-store")
                self.send_header("Connection", "close")
                self.end_headers()
                self.wfile.write(body)
                self.close_connection = True

            def do_GET(self):
                if self.path != "/health":
                    self._send(404, {"error": "not_found"})
                    return
                self._send(200, {"status": "ok", "service": "aether-worker"})

            def do_POST(self):
                if self.path != "/v1/tasks":
                    self._send(404, {"error": "not_found"})
                    return
                try:
                    length = int(self.headers.get("Content-Length", "0"))
                except ValueError:
                    self._send(400, {"error": "invalid_content_length"})
                    return
                if not 1 <= length <= 32768:
                    self._send(413, {"error": "request_too_large_or_empty"})
                    return
                raw_body = self.rfile.read(length)
                supplied = self.headers.get("Authorization", "")
                expected = "Bearer " + node.token
                if not hmac.compare_digest(supplied, expected):
                    self._send(401, {"error": "unauthorized"})
                    return
                try:
                    payload = json.loads(raw_body.decode("utf-8"))
                except (UnicodeDecodeError, json.JSONDecodeError):
                    self._send(400, {"error": "invalid_json"})
                    return
                if not isinstance(payload, dict) or set(payload) - {
                    "agent_id", "title", "description", "priority"
                }:
                    self._send(400, {"error": "invalid_task_schema"})
                    return
                agent = payload.get("agent_id")
                title = payload.get("title")
                description = payload.get("description")
                priority = payload.get("priority", 0)
                if not all(isinstance(value, str) and value.strip() for value in (agent, title, description)):
                    self._send(400, {"error": "agent_id_title_description_required"})
                    return
                if len(title) > 160 or len(description) > 8000 or len(agent) > 32:
                    self._send(400, {"error": "task_fields_exceed_limits"})
                    return
                if isinstance(priority, bool) or not isinstance(priority, int) or not -10 <= priority <= 10:
                    self._send(400, {"error": "priority_must_be_integer_between_minus_10_and_10"})
                    return
                if not node.slots.acquire(blocking=False):
                    self._send(429, {"error": "worker_at_capacity"})
                    return
                try:
                    store = node.coordinator.store
                    task = store.create_task(title, description, priority)
                    store.assign_task(task["task_id"], agent)
                    result = node.coordinator.execute_workspace_task(
                        task["task_id"], agent, node.allow_execution
                    )
                    review = node.coordinator.review_assigned_task(task["task_id"])
                    result["sentinel_review"] = review
                    result["task"] = store.get_task(task["task_id"])
                    self._send(200, result)
                except (KeyError, ValueError) as exc:
                    self._send(400, {"error": str(exc)})
                except Exception as exc:
                    self._send(500, {"error": "worker_execution_failed", "detail": str(exc)})
                finally:
                    node.slots.release()

            def log_message(self, *_):
                return

        server = ThreadingHTTPServer((self.host, self.port), Handler)
        server.daemon_threads = True
        if self.certfile and self.keyfile:
            context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
            context.minimum_version = ssl.TLSVersion.TLSv1_2
            context.load_cert_chain(self.certfile, self.keyfile)
            server.socket = context.wrap_socket(server.socket, server_side=True)
        return server

    def serve_forever(self):
        server = self.make_server()
        try:
            server.serve_forever(poll_interval=0.25)
        finally:
            server.server_close()
