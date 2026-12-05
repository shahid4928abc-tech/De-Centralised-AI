"""Client for authenticated remote AETHER worker nodes."""
import json
from urllib.parse import urlsplit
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
    ) -> dict:
        payload = json.dumps({
            "agent_id": agent_id,
            "title": title,
            "description": description,
            "priority": priority,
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
