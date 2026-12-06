"""Persistent task and collaboration store."""
from datetime import datetime, timezone
import hashlib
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
        remote_request_key: str | None = None,
        remote_request_hash: str | None = None,
    ) -> dict:
        if not isinstance(title, str) or not title.strip():
            raise ValueError("Task title cannot be empty.")
        if remote_request_key is not None:
            if not remote_request_key.strip() or not remote_request_hash:
                raise ValueError("Remote request key and hash are required together.")
            existing = self.get_task_by_remote_request(remote_request_key)
            if existing:
                if existing["remote_request_hash"] != remote_request_hash:
                    raise ValueError("Idempotency key was already used with a different task payload.")
                return existing
        if parent_task_id and self.get_task(parent_task_id) is None:
            raise KeyError(parent_task_id)
        task_id = str(uuid.uuid4())
        timestamp = now_utc()
        try:
            with self._connection() as db:
                db.execute(
                    """INSERT INTO tasks
                       (task_id, parent_task_id, title, description, status, priority,
                        created_at, updated_at, remote_request_key, remote_request_hash)
                       VALUES (?, ?, ?, ?, 'PENDING', ?, ?, ?, ?, ?)""",
                    (task_id, parent_task_id, title.strip(), description,
                     int(priority), timestamp, timestamp, remote_request_key,
                     remote_request_hash),
                )
        except sqlite3.IntegrityError:
            if remote_request_key is None:
                raise
            existing = self.get_task_by_remote_request(remote_request_key)
            if existing and existing["remote_request_hash"] == remote_request_hash:
                return existing
            if existing:
                raise ValueError("Idempotency key was already used with a different task payload.")
            raise
        return self.get_task(task_id)

    def get_task_by_remote_request(self, request_key: str) -> dict | None:
        with self._connection() as db:
            row = db.execute(
                "SELECT * FROM tasks WHERE remote_request_key = ?", (request_key,)
            ).fetchone()
        return dict(row) if row else None

    def claim_remote_task(self, task_id: str, agent_id: str) -> dict | None:
        """Atomically claim a newly-created remote task exactly once."""
        with self._connection() as db:
            cursor = db.execute(
                """UPDATE tasks SET assigned_agent = ?, status = 'ASSIGNED',
                   updated_at = ? WHERE task_id = ? AND status = 'PENDING'
                   AND remote_request_key IS NOT NULL""",
                (agent_id.strip().upper(), now_utc(), task_id),
            )
            if cursor.rowcount != 1:
                return None
            row = db.execute(
                "SELECT * FROM tasks WHERE task_id = ?", (task_id,)
            ).fetchone()
        return dict(row) if row else None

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
                    project_id: str = "aether",
                    message_id: str | None = None) -> dict:
        if not all(value.strip() for value in (sender, recipient, message_type, content)):
            raise ValueError("Message sender, recipient, type, and content are required.")
        message_id = message_id or str(uuid.uuid4())
        timestamp = now_utc()
        with self._connection() as db:
            cursor = db.execute(
                """INSERT OR IGNORE INTO messages
                   (message_id, project_id, sender, recipient, message_type,
                    task_id, content, status, created_at)
                   VALUES (?, ?, ?, ?, ?, ?, ?, 'created', ?)""",
                (message_id, project_id, sender, recipient, message_type,
                 task_id, content, timestamp),
            )
        return {
            "message_id": message_id,
            "created_at": timestamp,
            "inserted": cursor.rowcount == 1,
        }

    def get_message(self, message_id: str) -> dict | None:
        """Fetch one persisted mailbox message by its stable identifier."""
        with self._connection() as db:
            row = db.execute(
                "SELECT * FROM messages WHERE message_id = ?", (message_id,)
            ).fetchone()
        return dict(row) if row else None

    def get_inbox(self, agent_id: str, include_claimed: bool = False,
                  limit: int = 50) -> list[dict]:
        """Return pending messages addressed to one logical agent."""
        if not agent_id.strip():
            raise ValueError("Agent ID cannot be empty.")
        if not 1 <= limit <= 500:
            raise ValueError("Inbox limit must be between 1 and 500.")
        statuses = ("created", "claimed") if include_claimed else ("created",)
        placeholders = ",".join("?" for _ in statuses)
        with self._connection() as db:
            rows = db.execute(
                f"""SELECT * FROM messages
                    WHERE UPPER(recipient) = ? AND status IN ({placeholders})
                    ORDER BY created_at LIMIT ?""",
                (agent_id.upper(), *statuses, limit),
            ).fetchall()
        return [dict(row) for row in rows]

    def claim_message(self, message_id: str, agent_id: str) -> dict | None:
        """Atomically claim a pending message for its intended recipient."""
        if not agent_id.strip():
            raise ValueError("Agent ID cannot be empty.")
        with self._connection() as db:
            cursor = db.execute(
                """UPDATE messages SET status = 'claimed'
                   WHERE message_id = ? AND UPPER(recipient) = ?
                   AND status = 'created'""",
                (message_id, agent_id.upper()),
            )
            if cursor.rowcount != 1:
                return None
            row = db.execute(
                "SELECT * FROM messages WHERE message_id = ?", (message_id,)
            ).fetchone()
        return dict(row) if row else None

    def complete_message(self, message_id: str, agent_id: str) -> bool:
        """Acknowledge a message only by the agent that claimed it."""
        with self._connection() as db:
            cursor = db.execute(
                """UPDATE messages SET status = 'processed'
                   WHERE message_id = ? AND UPPER(recipient) = ?
                   AND status = 'claimed'""",
                (message_id, agent_id.upper()),
            )
        return cursor.rowcount == 1

    def release_message(self, message_id: str, agent_id: str) -> bool:
        """Return a claimed message to the inbox after a failed handling attempt."""
        with self._connection() as db:
            cursor = db.execute(
                """UPDATE messages SET status = 'created'
                   WHERE message_id = ? AND UPPER(recipient) = ?
                   AND status = 'claimed'""",
                (message_id, agent_id.upper()),
            )
        return cursor.rowcount == 1

    def add_knowledge(
        self, subject: str, content: str, namespace: str = "shared",
        project_id: str = "aether", source_node: str = "local",
        source_agent: str = "NEXUS", confidence: float = 0.5,
        expires_at: str | None = None, knowledge_id: str | None = None,
    ) -> dict:
        """Persist one immutable, idempotent knowledge record."""
        values = (subject, content, namespace, project_id, source_node, source_agent)
        if not all(isinstance(value, str) and value.strip() for value in values):
            raise ValueError("Knowledge fields cannot be empty.")
        if len(subject) > 200 or len(content.encode("utf-8")) > 16000:
            raise ValueError("Knowledge subject or content exceeds its size limit.")
        if len(namespace) > 80 or len(project_id) > 100 or len(source_node) > 100:
            raise ValueError("Knowledge scope or source exceeds its size limit.")
        if len(source_agent) > 64:
            raise ValueError("Knowledge source agent exceeds its size limit.")
        if isinstance(confidence, bool) or not isinstance(confidence, (int, float)) or not 0 <= confidence <= 1:
            raise ValueError("Knowledge confidence must be between 0 and 1.")
        if expires_at is not None:
            if not isinstance(expires_at, str):
                raise ValueError("Knowledge expiry must be an ISO timestamp.")
            try:
                expiry = datetime.fromisoformat(expires_at.replace("Z", "+00:00"))
                if expiry.tzinfo is None:
                    expiry = expiry.replace(tzinfo=timezone.utc)
                expires_at = expiry.astimezone(timezone.utc).isoformat()
            except ValueError as exc:
                raise ValueError("Knowledge expiry must be an ISO timestamp.") from exc
        knowledge_id = str(uuid.UUID(knowledge_id)) if knowledge_id else str(uuid.uuid4())
        content_hash = hashlib.sha256(content.encode("utf-8")).hexdigest()
        timestamp = now_utc()
        fields = (project_id, namespace, subject, content, content_hash,
                  source_node, source_agent, float(confidence), expires_at)
        with self._connection() as db:
            db.execute(
                """INSERT OR IGNORE INTO knowledge_entries
                   (knowledge_id, project_id, namespace, subject, content,
                    content_hash, source_node, source_agent, confidence,
                    created_at, expires_at)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (knowledge_id, project_id, namespace, subject, content,
                 content_hash, source_node, source_agent, float(confidence),
                 timestamp, expires_at),
            )
            row = db.execute(
                "SELECT * FROM knowledge_entries WHERE knowledge_id = ?",
                (knowledge_id,),
            ).fetchone()
        stored = dict(row) if row else None
        if stored is None:
            raise RuntimeError("Knowledge record could not be persisted.")
        stored_fields = tuple(stored[key] for key in (
            "project_id", "namespace", "subject", "content", "content_hash",
            "source_node", "source_agent", "confidence", "expires_at",
        ))
        if stored_fields != fields:
            raise ValueError("Knowledge ID already exists with different content.")
        return stored

    def get_knowledge(self, knowledge_id: str) -> dict | None:
        with self._connection() as db:
            row = db.execute(
                "SELECT * FROM knowledge_entries WHERE knowledge_id = ?",
                (knowledge_id,),
            ).fetchone()
        return dict(row) if row else None

    def list_knowledge(
        self, namespace: str | None = None, project_id: str = "aether",
        since: str | None = None, limit: int = 100,
    ) -> list[dict]:
        if not isinstance(limit, int) or isinstance(limit, bool) or not 1 <= limit <= 500:
            raise ValueError("Knowledge limit must be between 1 and 500.")
        query = """SELECT * FROM knowledge_entries
                   WHERE project_id = ?
                   AND (expires_at IS NULL OR expires_at > ?)"""
        params = [project_id, now_utc()]
        if namespace:
            query += " AND namespace = ?"
            params.append(namespace)
        if since:
            query += " AND created_at > ?"
            params.append(since)
        query += " ORDER BY created_at, knowledge_id LIMIT ?"
        params.append(limit)
        with self._connection() as db:
            rows = db.execute(query, params).fetchall()
        return [dict(row) for row in rows]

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

    def create_proposal(self, agent_id: str, title: str, description: str,
                        rationale: str = "", priority: int = 0) -> dict:
        """Store a bounded work proposal without executing or assigning it."""
        agent_id = agent_id.strip().upper()
        title = title.strip()
        description = description.strip()
        if not agent_id or not title or not description:
            raise ValueError("Proposal agent, title, and description are required.")
        if len(title) > 160 or len(description) > 8000 or len(rationale) > 4000:
            raise ValueError("Proposal content exceeds the allowed size.")
        proposal_id = str(uuid.uuid4())
        timestamp = now_utc()
        with self._connection() as db:
            db.execute(
                """INSERT INTO agent_proposals
                   (proposal_id, agent_id, title, description, rationale,
                    priority, status, created_at)
                   VALUES (?, ?, ?, ?, ?, ?, 'PENDING', ?)""",
                (proposal_id, agent_id, title, description, rationale,
                 max(-10, min(10, int(priority))), timestamp),
            )
        return self.get_proposal(proposal_id)

    def get_proposal(self, proposal_id: str) -> dict | None:
        with self._connection() as db:
            row = db.execute(
                "SELECT * FROM agent_proposals WHERE proposal_id = ?",
                (proposal_id,),
            ).fetchone()
        return dict(row) if row else None

    def list_proposals(self, status: str | None = None) -> list[dict]:
        with self._connection() as db:
            if status:
                rows = db.execute(
                    """SELECT * FROM agent_proposals WHERE status = ?
                       ORDER BY priority DESC, created_at""",
                    (status.upper(),),
                ).fetchall()
            else:
                rows = db.execute(
                    """SELECT * FROM agent_proposals
                       ORDER BY priority DESC, created_at"""
                ).fetchall()
        return [dict(row) for row in rows]

    def approve_proposal(self, proposal_id: str) -> dict:
        """Turn one pending proposal into a task; repeated approval is rejected."""
        with self._connection() as db:
            proposal = db.execute(
                "SELECT * FROM agent_proposals WHERE proposal_id = ?",
                (proposal_id,),
            ).fetchone()
            if proposal is None:
                raise KeyError(proposal_id)
            if proposal["status"] != "PENDING":
                raise ValueError("Only pending proposals can be approved.")
            task_id = str(uuid.uuid4())
            timestamp = now_utc()
            db.execute(
                """INSERT INTO tasks
                   (task_id, title, description, status, priority,
                    created_at, updated_at)
                   VALUES (?, ?, ?, 'PENDING', ?, ?, ?)""",
                (task_id, proposal["title"], proposal["description"],
                 proposal["priority"], timestamp, timestamp),
            )
            db.execute(
                """UPDATE agent_proposals
                   SET status = 'APPROVED', task_id = ?
                   WHERE proposal_id = ? AND status = 'PENDING'""",
                (task_id, proposal_id),
            )
        return self.get_task(task_id)

    def reject_proposal(self, proposal_id: str) -> dict:
        with self._connection() as db:
            cursor = db.execute(
                """UPDATE agent_proposals SET status = 'REJECTED'
                   WHERE proposal_id = ? AND status = 'PENDING'""",
                (proposal_id,),
            )
            if cursor.rowcount != 1:
                raise ValueError("Proposal is missing or is no longer pending.")
        return self.get_proposal(proposal_id)


    def start_assigned_task(self, task_id: str, agent_id: str) -> dict | None:
        """Atomically move an assigned task to RUNNING for its assigned agent."""
        agent_id = agent_id.strip().upper()
        if not agent_id:
            raise ValueError("Agent ID cannot be empty.")
        with self._connection() as db:
            cursor = db.execute(
                """UPDATE tasks SET status = 'RUNNING', updated_at = ?
                   WHERE task_id = ? AND UPPER(assigned_agent) = ?
                   AND status = 'ASSIGNED'""",
                (now_utc(), task_id, agent_id),
            )
            if cursor.rowcount != 1:
                return None
            row = db.execute(
                "SELECT * FROM tasks WHERE task_id = ?", (task_id,)
            ).fetchone()
        return dict(row) if row else None


    def add_dependency(self, task_id: str, depends_on_task_id: str) -> dict:
        """Make task_id wait for depends_on_task_id; reject cycles."""
        if task_id == depends_on_task_id:
            raise ValueError("A task cannot depend on itself.")
        with self._connection() as db:
            task = db.execute(
                "SELECT status FROM tasks WHERE task_id = ?", (task_id,)
            ).fetchone()
            prerequisite = db.execute(
                "SELECT status FROM tasks WHERE task_id = ?", (depends_on_task_id,)
            ).fetchone()
            if task is None or prerequisite is None:
                raise KeyError(task_id if task is None else depends_on_task_id)
            if task["status"] != "PENDING":
                raise ValueError("Dependencies can only be changed while a task is PENDING.")
            cycle = db.execute(
                """WITH RECURSIVE required(task_id) AS (
                       SELECT depends_on_task_id FROM task_dependencies
                       WHERE task_id = ?
                       UNION
                       SELECT td.depends_on_task_id
                       FROM task_dependencies td
                       JOIN required r ON td.task_id = r.task_id
                   )
                   SELECT 1 FROM required WHERE task_id = ? LIMIT 1""",
                (depends_on_task_id, task_id),
            ).fetchone()
            if cycle:
                raise ValueError("Dependency would create a cycle.")
            db.execute(
                """INSERT OR IGNORE INTO task_dependencies
                   (task_id, depends_on_task_id, created_at)
                   VALUES (?, ?, ?)""",
                (task_id, depends_on_task_id, now_utc()),
            )
        return self.get_task_dependencies(task_id)

    def get_task_dependencies(self, task_id: str) -> list[dict]:
        with self._connection() as db:
            rows = db.execute(
                """SELECT t.task_id, t.title, t.status
                   FROM task_dependencies d
                   JOIN tasks t ON t.task_id = d.depends_on_task_id
                   WHERE d.task_id = ?
                   ORDER BY t.created_at""",
                (task_id,),
            ).fetchall()
        return [dict(row) for row in rows]

    def get_blocked_tasks(self) -> list[dict]:
        """List pending tasks whose prerequisites are not all COMPLETED."""
        with self._connection() as db:
            rows = db.execute(
                """SELECT t.* FROM tasks t
                   WHERE t.status = 'PENDING'
                   AND EXISTS (
                       SELECT 1 FROM task_dependencies d
                       JOIN tasks p ON p.task_id = d.depends_on_task_id
                       WHERE d.task_id = t.task_id AND p.status <> 'COMPLETED'
                   )
                   ORDER BY t.priority DESC, t.created_at"""
            ).fetchall()
        return [dict(row) for row in rows]

    def schedule_ready_tasks(
        self, agent_ids: tuple[str, ...] = ("ATLAS", "FORGE"),
        limit: int = 3,
    ) -> list[dict]:
        """Atomically assign the highest-priority dependency-ready tasks."""
        agents = tuple(dict.fromkeys(agent.strip().upper() for agent in agent_ids))
        if not agents or any(not agent for agent in agents):
            raise ValueError("At least one valid worker agent is required.")
        if not 1 <= limit <= 100:
            raise ValueError("Scheduler limit must be between 1 and 100.")
        assigned = []
        with self._connection() as db:
            candidates = db.execute(
                """SELECT t.* FROM tasks t
                   WHERE t.status = 'PENDING'
                   AND NOT EXISTS (
                       SELECT 1 FROM task_dependencies d
                       JOIN tasks p ON p.task_id = d.depends_on_task_id
                       WHERE d.task_id = t.task_id AND p.status <> 'COMPLETED'
                   )
                   ORDER BY t.priority DESC, t.created_at, t.task_id
                   LIMIT ?""",
                (limit,),
            ).fetchall()
            loads = {}
            for agent in agents:
                loads[agent] = db.execute(
                    """SELECT COUNT(*) FROM tasks
                       WHERE UPPER(assigned_agent) = ?
                       AND status IN ('ASSIGNED', 'RUNNING')""",
                    (agent,),
                ).fetchone()[0]
            for candidate in candidates:
                agent = min(agents, key=lambda name: (loads[name], agents.index(name)))
                cursor = db.execute(
                    """UPDATE tasks SET assigned_agent = ?, status = 'ASSIGNED',
                       updated_at = ?
                       WHERE task_id = ? AND status = 'PENDING'""",
                    (agent, now_utc(), candidate["task_id"]),
                )
                if cursor.rowcount == 1:
                    row = db.execute(
                        "SELECT * FROM tasks WHERE task_id = ?",
                        (candidate["task_id"],),
                    ).fetchone()
                    assigned.append(dict(row))
                    loads[agent] += 1
        return assigned


    def retry_failed_task(self, task_id: str) -> dict:
        """Return a failed task to PENDING after an operator-requested retry."""
        with self._connection() as db:
            cursor = db.execute(
                """UPDATE tasks
                   SET status = 'PENDING', assigned_agent = NULL,
                       result = NULL, error = NULL, updated_at = ?
                   WHERE task_id = ? AND status = 'FAILED'""",
                (now_utc(), task_id),
            )
            if cursor.rowcount != 1:
                task = db.execute(
                    "SELECT status FROM tasks WHERE task_id = ?", (task_id,)
                ).fetchone()
                if task is None:
                    raise KeyError(task_id)
                raise ValueError(
                    f"Only FAILED tasks can be retried; current status is {task['status']}."
                )
        return self.get_task(task_id)


    def register_agent(
        self, agent_id: str, title: str, mission: str, instructions: str,
        provider: str = "ollama", capabilities: list[str] | None = None,
    ) -> dict:
        """Persist a bounded specialist profile; it does not create a new model."""
        import json
        import re

        agent_id = agent_id.strip().upper()
        if not re.fullmatch(r"[A-Z][A-Z0-9_]{1,31}", agent_id):
            raise ValueError("Agent ID must be 2-32 characters: A-Z, 0-9, underscore.")
        if agent_id in {"NEXUS", "ATLAS", "FORGE", "SENTINEL", "ORACLE"}:
            raise ValueError("Built-in agent IDs cannot be replaced.")
        fields = (title, mission, instructions, provider)
        if not all(isinstance(value, str) and value.strip() for value in fields):
            raise ValueError("Title, mission, instructions, and provider are required.")
        if len(title) > 100 or len(mission) > 1000 or len(instructions) > 5000:
            raise ValueError("Agent profile exceeds the configured size limits.")
        allowed = {
            "workspace.read", "workspace.write", "workspace.execute",
        }
        caps = sorted(set(capabilities or []))
        if any(cap not in allowed for cap in caps):
            raise ValueError("Unsupported capability requested.")
        timestamp = now_utc()
        with self._connection() as db:
            db.execute(
                """INSERT INTO agent_profiles
                   (agent_id, title, mission, instructions, provider,
                    capabilities, enabled, created_at)
                   VALUES (?, ?, ?, ?, ?, ?, 1, ?)
                   ON CONFLICT(agent_id) DO UPDATE SET
                     title=excluded.title, mission=excluded.mission,
                     instructions=excluded.instructions, provider=excluded.provider,
                     capabilities=excluded.capabilities, enabled=1""",
                (agent_id, title.strip(), mission.strip(), instructions.strip(),
                 provider.strip(), json.dumps(caps), timestamp),
            )
        return self.get_agent_profile(agent_id)

    def get_agent_profile(self, agent_id: str) -> dict | None:
        import json
        with self._connection() as db:
            row = db.execute(
                "SELECT * FROM agent_profiles WHERE agent_id = ?",
                (agent_id.strip().upper(),),
            ).fetchone()
        if row is None:
            return None
        result = dict(row)
        result["capabilities"] = json.loads(result["capabilities"])
        result["enabled"] = bool(result["enabled"])
        return result

    def list_agent_profiles(self, enabled_only: bool = True) -> list[dict]:
        import json
        query = "SELECT * FROM agent_profiles"
        if enabled_only:
            query += " WHERE enabled = 1"
        query += " ORDER BY agent_id"
        with self._connection() as db:
            rows = db.execute(query).fetchall()
        results = []
        for row in rows:
            item = dict(row)
            item["capabilities"] = json.loads(item["capabilities"])
            item["enabled"] = bool(item["enabled"])
            results.append(item)
        return results

    def disable_agent(self, agent_id: str) -> bool:
        with self._connection() as db:
            cursor = db.execute(
                "UPDATE agent_profiles SET enabled = 0 WHERE agent_id = ?",
                (agent_id.strip().upper(),),
            )
        return cursor.rowcount == 1
