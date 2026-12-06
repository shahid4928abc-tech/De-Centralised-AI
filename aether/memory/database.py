"""SQLite connection and schema initialization for AETHER."""
import sqlite3
from pathlib import Path


SCHEMA = """
CREATE TABLE IF NOT EXISTS tasks (
    task_id TEXT PRIMARY KEY,
    parent_task_id TEXT REFERENCES tasks(task_id),
    title TEXT NOT NULL,
    description TEXT NOT NULL DEFAULT '',
    assigned_agent TEXT,
    status TEXT NOT NULL,
    priority INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    result TEXT,
    error TEXT,
    remote_request_key TEXT,
    remote_request_hash TEXT
);

CREATE TABLE IF NOT EXISTS messages (
    message_id TEXT PRIMARY KEY,
    project_id TEXT NOT NULL,
    sender TEXT NOT NULL,
    recipient TEXT NOT NULL,
    message_type TEXT NOT NULL,
    task_id TEXT,
    content TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'created',
    created_at TEXT NOT NULL,
    FOREIGN KEY(task_id) REFERENCES tasks(task_id)
);

CREATE TABLE IF NOT EXISTS knowledge_entries (
    knowledge_id TEXT PRIMARY KEY,
    project_id TEXT NOT NULL,
    namespace TEXT NOT NULL,
    subject TEXT NOT NULL,
    content TEXT NOT NULL,
    content_hash TEXT NOT NULL,
    source_node TEXT NOT NULL,
    source_agent TEXT NOT NULL,
    confidence REAL NOT NULL DEFAULT 0.5,
    created_at TEXT NOT NULL,
    expires_at TEXT
);

CREATE INDEX IF NOT EXISTS idx_knowledge_scope
    ON knowledge_entries(project_id, namespace, created_at);

CREATE TABLE IF NOT EXISTS artifacts (
    artifact_id TEXT PRIMARY KEY,
    task_id TEXT NOT NULL,
    name TEXT NOT NULL,
    media_type TEXT NOT NULL DEFAULT 'text/plain',
    content TEXT NOT NULL,
    created_at TEXT NOT NULL,
    FOREIGN KEY(task_id) REFERENCES tasks(task_id)
);

CREATE TABLE IF NOT EXISTS agent_proposals (
    proposal_id TEXT PRIMARY KEY,
    agent_id TEXT NOT NULL,
    title TEXT NOT NULL,
    description TEXT NOT NULL,
    rationale TEXT NOT NULL DEFAULT '',
    priority INTEGER NOT NULL DEFAULT 0,
    status TEXT NOT NULL DEFAULT 'PENDING',
    task_id TEXT,
    created_at TEXT NOT NULL,
    FOREIGN KEY(task_id) REFERENCES tasks(task_id)
);

CREATE TABLE IF NOT EXISTS task_dependencies (
    task_id TEXT NOT NULL REFERENCES tasks(task_id) ON DELETE CASCADE,
    depends_on_task_id TEXT NOT NULL REFERENCES tasks(task_id) ON DELETE CASCADE,
    created_at TEXT NOT NULL,
    PRIMARY KEY(task_id, depends_on_task_id),
    CHECK(task_id <> depends_on_task_id)
);

CREATE TABLE IF NOT EXISTS agent_profiles (
    agent_id TEXT PRIMARY KEY,
    title TEXT NOT NULL,
    mission TEXT NOT NULL,
    instructions TEXT NOT NULL,
    provider TEXT NOT NULL DEFAULT 'ollama',
    capabilities TEXT NOT NULL DEFAULT '[]',
    enabled INTEGER NOT NULL DEFAULT 1,
    created_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_tasks_status_priority
    ON tasks(status, priority DESC, created_at);
CREATE INDEX IF NOT EXISTS idx_messages_task
    ON messages(task_id, created_at);
CREATE INDEX IF NOT EXISTS idx_artifacts_task
    ON artifacts(task_id, created_at);
CREATE INDEX IF NOT EXISTS idx_agent_proposals_status
    ON agent_proposals(status, priority DESC, created_at);
CREATE INDEX IF NOT EXISTS idx_task_dependencies_parent
    ON task_dependencies(depends_on_task_id);
CREATE INDEX IF NOT EXISTS idx_agent_profiles_enabled
    ON agent_profiles(enabled, agent_id);
"""


def connect(database_path: str = "./data/aether.db") -> sqlite3.Connection:
    path = Path(database_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(path)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")
    connection.executescript(SCHEMA)
    task_columns = {row["name"] for row in connection.execute("PRAGMA table_info(tasks)")}
    if "parent_task_id" not in task_columns:
        connection.execute(
            "ALTER TABLE tasks ADD COLUMN parent_task_id TEXT REFERENCES tasks(task_id)"
        )
    if "remote_request_key" not in task_columns:
        connection.execute("ALTER TABLE tasks ADD COLUMN remote_request_key TEXT")
    if "remote_request_hash" not in task_columns:
        connection.execute("ALTER TABLE tasks ADD COLUMN remote_request_hash TEXT")
    connection.execute(
        "CREATE UNIQUE INDEX IF NOT EXISTS idx_tasks_remote_request_key "
        "ON tasks(remote_request_key) WHERE remote_request_key IS NOT NULL"
    )
    return connection
