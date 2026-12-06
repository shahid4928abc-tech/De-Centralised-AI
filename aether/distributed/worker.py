"""Authenticated AETHER worker node for remote task execution."""
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import hmac
import hashlib
import ipaddress
import json
import re
import ssl
from urllib.parse import parse_qs, urlsplit
import threading
import uuid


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
        self.max_concurrent = max(1, min(int(max_concurrent), 8))
        self.max_connections = max(4, self.max_concurrent * 4)
        self.slots = threading.BoundedSemaphore(self.max_concurrent)

    def make_server(self):
        node = self

        class BoundedThreadingHTTPServer(ThreadingHTTPServer):
            daemon_threads = True

            def __init__(self, address, handler):
                self.request_slots = threading.BoundedSemaphore(node.max_connections)
                super().__init__(address, handler)

            def process_request(self, request, client_address):
                if not self.request_slots.acquire(blocking=False):
                    response = (
                        b"HTTP/1.1 503 Service Unavailable\r\n"
                        b"Connection: close\r\nContent-Length: 0\r\n\r\n"
                    )
                    try:
                        request.sendall(response)
                    finally:
                        self.shutdown_request(request)
                    return
                try:
                    super().process_request(request, client_address)
                except Exception:
                    self.request_slots.release()
                    raise

            def process_request_thread(self, request, client_address):
                try:
                    super().process_request_thread(request, client_address)
                finally:
                    self.request_slots.release()

        class Handler(BaseHTTPRequestHandler):
            server_version = "AETHER-Worker"
            sys_version = ""

            def setup(self):
                super().setup()
                self.connection.settimeout(10)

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

            def _authorized(self):
                supplied = self.headers.get("Authorization", "")
                return hmac.compare_digest(supplied, "Bearer " + node.token)

            def do_GET(self):
                if self.path == "/health":
                    self._send(200, {"status": "ok", "service": "aether-worker"})
                    return
                parsed = urlsplit(self.path)
                if parsed.path == "/v1/knowledge":
                    if not self._authorized():
                        self._send(401, {"error": "unauthorized"})
                        return
                    try:
                        params = parse_qs(parsed.query)
                        namespace = params.get("namespace", [None])[0]
                        project_id = params.get("project_id", ["aether"])[0]
                        since = params.get("since", [None])[0]
                        limit = int(params.get("limit", ["100"])[0])
                        if namespace is not None and (not namespace.strip() or len(namespace) > 80):
                            raise ValueError
                        if not isinstance(project_id, str) or not project_id.strip() or len(project_id) > 100:
                            raise ValueError
                        entries = node.coordinator.store.list_knowledge(
                            namespace=namespace, project_id=project_id,
                            since=since, limit=limit,
                        )
                    except (ValueError, TypeError):
                        self._send(400, {"error": "invalid_knowledge_query"})
                        return
                    self._send(200, {"entries": entries})
                    return
                if parsed.path.startswith("/v1/inbox/"):
                    if not self._authorized():
                        self._send(401, {"error": "unauthorized"})
                        return
                    agent_id = parsed.path.removeprefix("/v1/inbox/")
                    if not re.fullmatch(r"[A-Za-z][A-Za-z0-9_]{1,31}", agent_id):
                        self._send(400, {"error": "invalid_agent_id"})
                        return
                    try:
                        values = parse_qs(parsed.query).get("limit", ["50"])
                        limit = int(values[0])
                        messages = node.coordinator.store.get_inbox(agent_id, limit=limit)
                    except (ValueError, TypeError):
                        self._send(400, {"error": "invalid_inbox_limit"})
                        return
                    self._send(200, {"agent_id": agent_id.upper(), "messages": messages})
                    return
                if not parsed.path.startswith("/v1/tasks/") or parsed.query:
                    self._send(404, {"error": "not_found"})
                    return
                if not self._authorized():
                    self._send(401, {"error": "unauthorized"})
                    return
                task_id = parsed.path.removeprefix("/v1/tasks/")
                try:
                    task_id = str(uuid.UUID(task_id))
                except ValueError:
                    self._send(404, {"error": "not_found"})
                    return
                task = node.coordinator.store.get_task(task_id)
                if task is None or task.get("remote_request_key") is None:
                    self._send(404, {"error": "not_found"})
                    return
                self._send(200, {
                    "task_id": task["task_id"],
                    "status": task["status"],
                    "assigned_agent": task["assigned_agent"],
                    "updated_at": task["updated_at"],
                    "result": task["result"],
                    "error": task["error"],
                })

            def do_POST(self):
                if self.path.startswith("/v1/messages/"):
                    if not self._authorized():
                        self._send(401, {"error": "unauthorized"})
                        return
                    parts = self.path.strip("/").split("/")
                    if len(parts) != 4 or parts[0] != "v1" or parts[1] != "messages":
                        self._send(404, {"error": "not_found"})
                        return
                    try:
                        message_id = str(uuid.UUID(parts[2]))
                    except ValueError:
                        self._send(404, {"error": "not_found"})
                        return
                    agent_id = self.headers.get("X-AETHER-Agent", "")
                    if not re.fullmatch(r"[A-Za-z][A-Za-z0-9_]{1,31}", agent_id):
                        self._send(400, {"error": "valid_agent_header_required"})
                        return
                    store = node.coordinator.store
                    if parts[3] == "claim":
                        message = store.claim_message(message_id, agent_id)
                        if message is None:
                            self._send(409, {"error": "message_unavailable"})
                        else:
                            self._send(200, {"message": message})
                        return
                    if parts[3] == "ack":
                        changed = store.complete_message(message_id, agent_id)
                    elif parts[3] == "release":
                        changed = store.release_message(message_id, agent_id)
                    else:
                        self._send(404, {"error": "not_found"})
                        return
                    self._send(200 if changed else 409, {"updated": bool(changed)})
                    return
                if self.path == "/v1/knowledge":
                    try:
                        length = int(self.headers.get("Content-Length", "0"))
                    except ValueError:
                        self._send(400, {"error": "invalid_content_length"})
                        return
                    if not 1 <= length <= 32768:
                        self._send(413, {"error": "request_too_large_or_empty"})
                        return
                    if not self._authorized():
                        self._send(401, {"error": "unauthorized"})
                        return
                    try:
                        raw_body = self.rfile.read(length)
                    except (TimeoutError, OSError):
                        self._send(408, {"error": "request_body_timeout"})
                        return
                    if len(raw_body) != length:
                        self._send(400, {"error": "incomplete_request_body"})
                        return
                    try:
                        payload = json.loads(raw_body.decode("utf-8"))
                    except (UnicodeDecodeError, json.JSONDecodeError):
                        self._send(400, {"error": "invalid_json"})
                        return
                    allowed = {"knowledge_id", "subject", "content", "namespace",
                               "project_id", "source_node", "source_agent",
                               "confidence", "expires_at"}
                    if not isinstance(payload, dict) or set(payload) - allowed:
                        self._send(400, {"error": "invalid_knowledge_schema"})
                        return
                    try:
                        entry = node.coordinator.store.add_knowledge(
                            subject=payload.get("subject"),
                            content=payload.get("content"),
                            namespace=payload.get("namespace", "shared"),
                            project_id=payload.get("project_id", "aether"),
                            source_node=payload.get("source_node", "remote"),
                            source_agent=payload.get("source_agent", "NEXUS"),
                            confidence=payload.get("confidence", 0.5),
                            expires_at=payload.get("expires_at"),
                            knowledge_id=payload.get("knowledge_id"),
                        )
                    except (ValueError, TypeError, AttributeError):
                        self._send(400, {"error": "invalid_knowledge_record_or_id_conflict"})
                        return
                    self._send(201, {"entry": entry})
                    return
                if self.path == "/v1/messages":
                    try:
                        length = int(self.headers.get("Content-Length", "0"))
                    except ValueError:
                        self._send(400, {"error": "invalid_content_length"})
                        return
                    if not 1 <= length <= 32768:
                        self._send(413, {"error": "request_too_large_or_empty"})
                        return
                    if not self._authorized():
                        self._send(401, {"error": "unauthorized"})
                        return
                    try:
                        raw_body = self.rfile.read(length)
                    except (TimeoutError, OSError):
                        self._send(408, {"error": "request_body_timeout"})
                        return
                    if len(raw_body) != length:
                        self._send(400, {"error": "incomplete_request_body"})
                        return
                    try:
                        payload = json.loads(raw_body.decode("utf-8"))
                    except (UnicodeDecodeError, json.JSONDecodeError):
                        self._send(400, {"error": "invalid_json"})
                        return
                    allowed = {"message_id", "sender", "recipient", "message_type",
                               "content", "task_id", "project_id"}
                    if not isinstance(payload, dict) or set(payload) - allowed:
                        self._send(400, {"error": "invalid_message_schema"})
                        return
                    sender, recipient = payload.get("sender"), payload.get("recipient")
                    message_type, content = payload.get("message_type"), payload.get("content")
                    if not all(isinstance(value, str) and value.strip()
                               for value in (sender, recipient, message_type, content)):
                        self._send(400, {"error": "message_fields_required"})
                        return
                    if (len(sender) > 64 or len(recipient) > 64 or
                            len(message_type) > 40 or len(content.encode("utf-8")) > 16000):
                        self._send(413, {"error": "message_fields_exceed_limits"})
                        return
                    try:
                        message_id = str(uuid.UUID(payload.get("message_id") or str(uuid.uuid4())))
                        task_id = payload.get("task_id")
                        if task_id is not None:
                            task_id = str(uuid.UUID(task_id))
                    except (ValueError, TypeError, AttributeError):
                        self._send(400, {"error": "invalid_message_or_task_id"})
                        return
                    project_id = payload.get("project_id", "aether")
                    if not isinstance(project_id, str) or not project_id.strip() or len(project_id) > 100:
                        self._send(400, {"error": "invalid_project_id"})
                        return
                    store = node.coordinator.store
                    if task_id is not None and store.get_task(task_id) is None:
                        self._send(400, {"error": "unknown_task_reference"})
                        return
                    fields = (sender, recipient, message_type, content, task_id, project_id)
                    existing = store.get_message(message_id)
                    if existing and tuple(existing[k] for k in
                            ("sender", "recipient", "message_type", "content", "task_id", "project_id")) != fields:
                        self._send(409, {"error": "message_id_payload_conflict"})
                        return
                    result = store.add_message(
                        sender, recipient, message_type, content, task_id,
                        project_id, message_id,
                    )
                    stored = store.get_message(message_id)
                    if tuple(stored[k] for k in
                            ("sender", "recipient", "message_type", "content", "task_id", "project_id")) != fields:
                        self._send(409, {"error": "message_id_payload_conflict"})
                        return
                    self._send(201 if result["inserted"] else 200, {
                        "message_id": message_id, "inserted": result["inserted"],
                        "created_at": stored["created_at"],
                    })
                    return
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
                if not self._authorized():
                    self._send(401, {"error": "unauthorized"})
                    return
                try:
                    raw_body = self.rfile.read(length)
                except (TimeoutError, OSError):
                    self._send(408, {"error": "request_body_timeout"})
                    return
                if len(raw_body) != length:
                    self._send(400, {"error": "incomplete_request_body"})
                    return
                try:
                    payload = json.loads(raw_body.decode("utf-8"))
                except (UnicodeDecodeError, json.JSONDecodeError):
                    self._send(400, {"error": "invalid_json"})
                    return
                if not isinstance(payload, dict) or set(payload) - {
                    "agent_id", "title", "description", "priority", "request_id"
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
                request_id = payload.get("request_id")
                if request_id is not None and (
                    not isinstance(request_id, str) or
                    not 1 <= len(request_id) <= 128 or
                    any(not (ch.isalnum() or ch in "._:-") for ch in request_id)
                ):
                    self._send(400, {"error": "invalid_request_id"})
                    return
                if request_id is None:
                    request_id = str(uuid.uuid4())
                if not node.slots.acquire(blocking=False):
                    self._send(429, {"error": "worker_at_capacity"})
                    return
                try:
                    store = node.coordinator.store
                    task_payload = {
                        "agent_id": agent.upper(), "title": title.strip(),
                        "description": description, "priority": priority,
                    }
                    payload_hash = hashlib.sha256(
                        json.dumps(task_payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
                    ).hexdigest()
                    task = store.create_task(
                        title, description, priority,
                        remote_request_key=request_id,
                        remote_request_hash=payload_hash,
                    )
                    claimed = store.claim_remote_task(task["task_id"], agent)
                    if claimed is None:
                        current = store.get_task(task["task_id"])
                        self._send(202, {
                            "request_id": request_id,
                            "task_id": task["task_id"],
                            "status": current["status"],
                            "task": current,
                            "duplicate": True,
                        })
                        return
                    result = node.coordinator.execute_workspace_task(
                        task["task_id"], agent, node.allow_execution
                    )
                    review = node.coordinator.review_assigned_task(task["task_id"])
                    result["sentinel_review"] = review
                    result["task"] = store.get_task(task["task_id"])
                    result["request_id"] = request_id
                    result["duplicate"] = False
                    self._send(200, result)
                except (KeyError, ValueError):
                    self._send(400, {"error": "invalid_task_or_idempotency_conflict"})
                except Exception:
                    self._send(500, {"error": "worker_execution_failed"})
                finally:
                    node.slots.release()

            def log_message(self, *_):
                return

        server = BoundedThreadingHTTPServer((self.host, self.port), Handler)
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
