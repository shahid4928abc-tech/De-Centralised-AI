"""Persistent task and collaboration store."""
from datetime import datetime, timezone
import sqlite3
import uuid
from contextlib import contextmanager
from typing import Iterator

from .database import connect


TASK_STATUSES = {
    "PENDING", "ASSIGNED", "RUNNING", "REVIEW", "COMPLETED",
    "FAILED", "BLOCKED", "NEEDS_REVISION", "REVIEW_APPROVED",
}

TRANSITIONS = {
    "PENDING": {"ASSIGNED", "BLOCKED", "FAILED"},
    "ASSIGNED": {"RUNNING", "PENDING", "BLOCKED", "FAILED"},
    "RUNNING": {"REVIEW", "COMPLETED", "FAILED", "BLOCKED", "NEEDS_REVISION"},
    "REVIEW": {"REVIEW_APPROVED", "COMPLETED", "NEEDS_REVISION", "FAILED", "BLOCKED"},
    "REVIEW_APPROVED": {"COMPLETED", "NEEDS_REVISION"},
    "NEEDS_REVISION": {"ASSIGNED", "RUNNING", "FAILED", "BLOCKED"},
    "BLOCKED": {"PENDING", "ASSIGNED", "FAILED"},
    "FAILED": {"PENDING"},
    "COMPLETED": set(),
}


def now_utc() -> str:
    return datetime.now(timezone.utc).isoformat()


class TaskStore:
    def __init__(self, database_path: str = "./data/aether.db"):
        self.database_path = database_path
        with self._connection():
            pass

    @contextmanager
    def _connection(self) -> Iterator[sqlite3.Connection]:
        db = connect(self.database_path)
        try:
            with db:
                yield db
        finally:
            db.close()

    def create_task(
        self, title: str, description: str = "", priority: int = 0,
        parent_task_id: str | None = None,
    ) -> dict:
        if not title.strip():
            raise ValueError("Task title cannot be empty.")
        if parent_task_id and self.get_task(parent_task_id) is None:
            raise KeyError(parent_task_id)
        task_id = str(uuid.uuid4())
        timestamp = now_utc()
        with self._connection() as db:
            db.execute(
                """INSERT INTO tasks
                   (task_id, parent_task_id, title, description, status, priority,
                    created_at, updated_at)
                   VALUES (?, ?, ?, ?, 'PENDING', ?, ?, ?)""",
                (task_id, parent_task_id, title.strip(), description,
                 int(priority), timestamp, timestamp),
            )
        return self.get_task(task_id)

    def get_task(self, task_id: str) -> dict | None:
        with self._connection() as db:
            row = db.execute(
                "SELECT * FROM tasks WHERE task_id = ?", (task_id,)
            ).fetchone()
        return dict(row) if row else None

    def list_tasks(self, status: str | None = None) -> list[dict]:
        with self._connection() as db:
            if status:
                rows = db.execute(
                    """SELECT * FROM tasks WHERE status = ?
                       ORDER BY priority DESC, created_at""",
                    (status.upper(),)
                ).fetchall()
            else:
                rows = db.execute(
                    "SELECT * FROM tasks ORDER BY priority DESC, created_at"
                ).fetchall()
        return [dict(row) for row in rows]

    def get_task_bundle(self, task_id: str) -> dict | None:
        """Return a complete run, including each worker's own records."""
        task = self.get_task(task_id)
        if task is None:
            return None
        children = [
            item for item in self.list_tasks()
            if item["parent_task_id"] == task_id
        ]
        for child in children:
            child["messages"] = self.get_messages(child["task_id"])
            child["artifacts"] = self.get_artifacts(child["task_id"])
        return {
            "task": task,
            "children": children,
            "messages": self.get_messages(task_id),
            "artifacts": self.get_artifacts(task_id),
        }

    def assign_task(self, task_id: str, agent_id: str) -> dict:
        if not agent_id.strip():
            raise ValueError("Agent ID cannot be empty.")
        task = self.get_task(task_id)
        if task is None:
            raise KeyError(task_id)
        if task["status"] not in {"PENDING", "NEEDS_REVISION", "BLOCKED"}:
            raise ValueError(f"Cannot assign a task in {task['status']} state.")
        timestamp = now_utc()
        with self._connection() as db:
            db.execute(
                """UPDATE tasks SET assigned_agent = ?, status = 'ASSIGNED',
                   updated_at = ? WHERE task_id = ?""",
                (agent_id.upper(), timestamp, task_id),
            )
        return self.get_task(task_id)

    def transition(self, task_id: str, new_status: str, result: str | None = None,
                   error: str | None = None) -> dict:
        new_status = new_status.upper()
        if new_status not in TASK_STATUSES:
            raise ValueError(f"Unknown task status: {new_status}")
        task = self.get_task(task_id)
        if task is None:
            raise KeyError(task_id)
        old_status = task["status"]
        if new_status not in TRANSITIONS[old_status]:
            raise ValueError(f"Invalid task transition: {old_status} -> {new_status}")
        with self._connection() as db:
            db.execute(
                """UPDATE tasks SET status = ?, updated_at = ?,
                   result = COALESCE(?, result), error = COALESCE(?, error)
                   WHERE task_id = ?""",
                (new_status, now_utc(), result, error, task_id),
            )
        return self.get_task(task_id)

    def add_message(self, sender: str, recipient: str, message_type: str,
                    content: str, task_id: str | None = None,
                    project_id: str = "aether") -> dict:
        if not all(value.strip() for value in (sender, recipient, message_type, content)):
            raise ValueError("Message sender, recipient, type, and content are required.")
        message_id = str(uuid.uuid4())
        timestamp = now_utc()
        with self._connection() as db:
            db.execute(
                """INSERT INTO messages
                   (message_id, project_id, sender, recipient, message_type,
                    task_id, content, created_at)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
                (message_id, project_id, sender, recipient, message_type,
                 task_id, content, timestamp),
            )
        return {"message_id": message_id, "created_at": timestamp}

    def add_artifact(self, task_id: str, name: str, content: str,
                     media_type: str = "text/plain") -> dict:
        if self.get_task(task_id) is None:
            raise KeyError(task_id)
        if not name.strip():
            raise ValueError("Artifact name cannot be empty.")
        artifact_id = str(uuid.uuid4())
        timestamp = now_utc()
        with self._connection() as db:
            db.execute(
                """INSERT INTO artifacts
                   (artifact_id, task_id, name, media_type, content, created_at)
                   VALUES (?, ?, ?, ?, ?, ?)""",
                (artifact_id, task_id, name, media_type, content, timestamp),
            )
        return {"artifact_id": artifact_id, "created_at": timestamp}

    def get_messages(self, task_id: str) -> list[dict]:
        with self._connection() as db:
            rows = db.execute(
                "SELECT * FROM messages WHERE task_id = ? ORDER BY created_at",
                (task_id,)
            ).fetchall()
        return [dict(row) for row in rows]

    def get_artifacts(self, task_id: str) -> list[dict]:
        with self._connection() as db:
            rows = db.execute(
                "SELECT * FROM artifacts WHERE task_id = ? ORDER BY created_at",
                (task_id,)
            ).fetchall()
        return [dict(row) for row in rows]
