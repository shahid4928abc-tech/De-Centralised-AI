"""Client for authenticated remote AETHER worker nodes."""
import json
import uuid
from urllib.parse import quote, urlsplit
import urllib.error
import urllib.request


class RemoteWorkerError(RuntimeError):
    pass


class RemoteWorkerClient:
    def __init__(self, base_url: str, token: str, timeout: int = 240):
        parsed = urlsplit(base_url)
        if parsed.scheme not in {"http", "https"} or not parsed.hostname:
            raise ValueError("Worker URL must be an absolute HTTP(S) URL.")
        if parsed.username or parsed.password or parsed.query or parsed.fragment:
            raise ValueError("Worker URL cannot contain credentials, query, or fragment.")
        loopback = parsed.hostname.lower() == "localhost" or parsed.hostname in {"127.0.0.1", "::1"}
        if parsed.scheme != "https" and not loopback:
            raise ValueError("Remote worker URLs must use HTTPS.")
        if not isinstance(token, str) or len(token) < 32:
            raise ValueError("Worker token must contain at least 32 characters.")
        self.base_url = base_url.rstrip("/")
        self.token = token
        self.timeout = max(5, min(int(timeout), 300))

    def health(self) -> dict:
        request = urllib.request.Request(self.base_url + "/health", method="GET")
        try:
            with urllib.request.urlopen(request, timeout=10) as response:
                return json.loads(response.read().decode("utf-8"))
        except (urllib.error.URLError, ValueError) as exc:
            raise RemoteWorkerError(f"Worker health check failed: {exc}") from exc

    def submit_task(
        self, agent_id: str, title: str, description: str, priority: int = 0,
        request_id: str | None = None,
    ) -> dict:
        request_id = request_id or str(uuid.uuid4())
        payload = json.dumps({
            "agent_id": agent_id,
            "title": title,
            "description": description,
            "priority": priority,
            "request_id": request_id,
        }).encode("utf-8")
        request = urllib.request.Request(
            self.base_url + "/v1/tasks",
            data=payload,
            headers={
                "Content-Type": "application/json",
                "Authorization": "Bearer " + self.token,
            },
            method="POST",
        )
        try:
            with urllib.request.urlopen(request, timeout=self.timeout) as response:
                return json.loads(response.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            detail = exc.read(4096).decode("utf-8", errors="replace")
            raise RemoteWorkerError(f"Worker rejected the task ({exc.code}): {detail}") from exc
        except (urllib.error.URLError, ValueError) as exc:
            raise RemoteWorkerError(f"Remote task failed: {exc}") from exc

    def publish_knowledge(self, entry: dict) -> dict:
        """Publish one immutable knowledge record to a peer worker."""
        if not isinstance(entry, dict):
            raise ValueError("Knowledge entry must be a dictionary.")
        allowed = {
            "knowledge_id", "subject", "content", "namespace", "project_id",
            "source_node", "source_agent", "confidence", "expires_at",
        }
        if set(entry) - (allowed | {"content_hash", "created_at"}):
            raise ValueError("Knowledge entry contains unsupported fields.")
        payload_entry = {key: entry[key] for key in allowed if key in entry}
        payload = json.dumps(payload_entry).encode("utf-8")
        request = urllib.request.Request(
            self.base_url + "/v1/knowledge", data=payload,
            headers={"Content-Type": "application/json",
                     "Authorization": "Bearer " + self.token},
            method="POST",
        )
        try:
            with urllib.request.urlopen(request, timeout=10) as response:
                return json.loads(response.read().decode("utf-8"))["entry"]
        except urllib.error.HTTPError as exc:
            detail = exc.read(4096).decode("utf-8", errors="replace")
            raise RemoteWorkerError(f"Knowledge publish rejected ({exc.code}): {detail}") from exc
        except (urllib.error.URLError, ValueError, KeyError) as exc:
            raise RemoteWorkerError(f"Knowledge publish failed: {exc}") from exc

    def list_knowledge(
        self, namespace: str | None = None, project_id: str = "aether",
        since: str | None = None, limit: int = 100,
    ) -> list[dict]:
        if not isinstance(limit, int) or isinstance(limit, bool) or not 1 <= limit <= 500:
            raise ValueError("Knowledge limit must be between 1 and 500.")
        from urllib.parse import urlencode
        params = {"project_id": project_id, "limit": str(limit)}
        if namespace:
            params["namespace"] = namespace
        if since:
            params["since"] = since
        request = urllib.request.Request(
            self.base_url + "/v1/knowledge?" + urlencode(params),
            headers={"Authorization": "Bearer " + self.token}, method="GET",
        )
        try:
            with urllib.request.urlopen(request, timeout=10) as response:
                return json.loads(response.read().decode("utf-8"))["entries"]
        except urllib.error.HTTPError as exc:
            detail = exc.read(4096).decode("utf-8", errors="replace")
            raise RemoteWorkerError(f"Knowledge query rejected ({exc.code}): {detail}") from exc
        except (urllib.error.URLError, ValueError, KeyError) as exc:
            raise RemoteWorkerError(f"Knowledge query failed: {exc}") from exc

    def sync_knowledge(self, entries: list[dict]) -> dict:
        """Idempotently replicate a bounded batch of local knowledge to this peer."""
        if not isinstance(entries, list) or len(entries) > 100:
            raise ValueError("Knowledge sync accepts a list of at most 100 entries.")
        published = 0
        for entry in entries:
            self.publish_knowledge(entry)
            published += 1
        return {"published": published}

    def sync_store(
        self, store, namespace: str | None = None,
        project_id: str = "aether", limit: int = 100,
    ) -> dict:
        """Exchange one bounded knowledge page in both directions with a peer."""
        if not isinstance(limit, int) or isinstance(limit, bool) or not 1 <= limit <= 100:
            raise ValueError("Bidirectional sync limit must be between 1 and 100.")
        local_entries = store.list_knowledge(
            namespace=namespace, project_id=project_id, limit=limit
        )
        pushed = self.sync_knowledge(local_entries)["published"]
        pulled = self.pull_knowledge(
            store, namespace=namespace, project_id=project_id, limit=limit
        )["pulled"]
        return {"pushed": pushed, "pulled": pulled}

    def pull_knowledge(
        self, store, namespace: str | None = None,
        project_id: str = "aether", since: str | None = None,
        limit: int = 100,
    ) -> dict:
        """Import peer knowledge into a local TaskStore, preserving record IDs."""
        entries = self.list_knowledge(
            namespace=namespace, project_id=project_id, since=since, limit=limit
        )
        imported = 0
        for entry in entries:
            store.add_knowledge(
                knowledge_id=entry["knowledge_id"],
                subject=entry["subject"],
                content=entry["content"],
                namespace=entry["namespace"],
                project_id=entry["project_id"],
                source_node=entry["source_node"],
                source_agent=entry["source_agent"],
                confidence=entry["confidence"],
                expires_at=entry["expires_at"],
            )
            imported += 1
        return {"pulled": imported}

    def send_message(
        self, sender: str, recipient: str, message_type: str, content: str,
        task_id: str | None = None, project_id: str = "aether",
        message_id: str | None = None,
    ) -> dict:
        """Deliver one idempotent mailbox message to a remote AETHER node."""
        message_id = str(uuid.UUID(message_id)) if message_id else str(uuid.uuid4())
        payload = json.dumps({
            "message_id": message_id, "sender": sender, "recipient": recipient,
            "message_type": message_type, "content": content,
            "task_id": task_id, "project_id": project_id,
        }).encode("utf-8")
        request = urllib.request.Request(
            self.base_url + "/v1/messages", data=payload,
            headers={"Content-Type": "application/json",
                     "Authorization": "Bearer " + self.token},
            method="POST",
        )
        try:
            with urllib.request.urlopen(request, timeout=10) as response:
                return json.loads(response.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            detail = exc.read(4096).decode("utf-8", errors="replace")
            raise RemoteWorkerError(f"Message relay rejected ({exc.code}): {detail}") from exc
        except (urllib.error.URLError, ValueError) as exc:
            raise RemoteWorkerError(f"Message relay failed: {exc}") from exc

    def get_inbox(self, agent_id: str, limit: int = 50) -> list[dict]:
        if not isinstance(limit, int) or isinstance(limit, bool) or not 1 <= limit <= 500:
            raise ValueError("Inbox limit must be between 1 and 500.")
        path = "/v1/inbox/" + quote(agent_id, safe="") + "?limit=" + str(limit)
        request = urllib.request.Request(
            self.base_url + path,
            headers={"Authorization": "Bearer " + self.token}, method="GET",
        )
        try:
            with urllib.request.urlopen(request, timeout=10) as response:
                return json.loads(response.read().decode("utf-8"))["messages"]
        except urllib.error.HTTPError as exc:
            detail = exc.read(4096).decode("utf-8", errors="replace")
            raise RemoteWorkerError(f"Inbox request rejected ({exc.code}): {detail}") from exc
        except (urllib.error.URLError, ValueError, KeyError) as exc:
            raise RemoteWorkerError(f"Inbox request failed: {exc}") from exc

    def _message_action(self, message_id: str, agent_id: str, action: str) -> dict:
        try:
            normalized = str(uuid.UUID(message_id))
        except (ValueError, TypeError, AttributeError) as exc:
            raise ValueError("Message ID must be a UUID.") from exc
        if action not in {"claim", "ack", "release"}:
            raise ValueError("Unsupported mailbox action.")
        request = urllib.request.Request(
            self.base_url + f"/v1/messages/{normalized}/{action}",
            headers={"Authorization": "Bearer " + self.token,
                     "X-AETHER-Agent": agent_id},
            data=b"", method="POST",
        )
        try:
            with urllib.request.urlopen(request, timeout=10) as response:
                return json.loads(response.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            detail = exc.read(4096).decode("utf-8", errors="replace")
            raise RemoteWorkerError(f"Mailbox action rejected ({exc.code}): {detail}") from exc
        except (urllib.error.URLError, ValueError) as exc:
            raise RemoteWorkerError(f"Mailbox action failed: {exc}") from exc

    def claim_message(self, message_id: str, agent_id: str) -> dict:
        return self._message_action(message_id, agent_id, "claim")["message"]

    def acknowledge_message(self, message_id: str, agent_id: str) -> bool:
        return self._message_action(message_id, agent_id, "ack")["updated"]

    def release_message(self, message_id: str, agent_id: str) -> bool:
        return self._message_action(message_id, agent_id, "release")["updated"]

    def get_task(self, task_id: str) -> dict:
        """Fetch the latest status and result for a remote task."""
        try:
            normalized = str(uuid.UUID(task_id))
        except (ValueError, TypeError, AttributeError) as exc:
            raise ValueError("Remote task ID must be a UUID.") from exc
        request = urllib.request.Request(
            self.base_url + "/v1/tasks/" + normalized,
            headers={"Authorization": "Bearer " + self.token},
            method="GET",
        )
        try:
            with urllib.request.urlopen(request, timeout=10) as response:
                return json.loads(response.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            detail = exc.read(4096).decode("utf-8", errors="replace")
            raise RemoteWorkerError(
                f"Worker rejected the status request ({exc.code}): {detail}"
            ) from exc
        except (urllib.error.URLError, ValueError) as exc:
            raise RemoteWorkerError(f"Remote task status failed: {exc}") from exc
