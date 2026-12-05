"""SQLite persistence for AMAE tasks and events."""
import json, os, sqlite3
from pathlib import Path
from datetime import datetime, timezone
from uuid import uuid4

def utcnow():
    return datetime.now(timezone.utc).isoformat()

class Store:
    def __init__(self, path=None):
        self.path = path or os.getenv("AMAE_DATABASE_PATH", "./data/amae.db")
        self._uri = self.path == ":memory:"
        self._dsn = f"file:amae_{uuid4().hex}?mode=memory&cache=shared" if self._uri else self.path
        self._keeper = sqlite3.connect(self._dsn, uri=self._uri) if self._uri else None
        if not self._uri:
            Path(self.path).parent.mkdir(parents=True, exist_ok=True)
        self._init()

    def _connect(self):
        c = sqlite3.connect(self._dsn, uri=self._uri)
        c.row_factory = sqlite3.Row
        return c

    def _init(self):
        with self._connect() as c:
            c.execute("""CREATE TABLE IF NOT EXISTS tasks (
                id TEXT PRIMARY KEY, description TEXT NOT NULL, status TEXT NOT NULL,
                result TEXT, created_at TEXT NOT NULL, updated_at TEXT NOT NULL)""")
            c.execute("""CREATE TABLE IF NOT EXISTS events (
                id INTEGER PRIMARY KEY AUTOINCREMENT, task_id TEXT NOT NULL,
                event_type TEXT NOT NULL, payload TEXT NOT NULL, created_at TEXT NOT NULL)""")

    def create_task(self, task_id, description):
        now = utcnow()
        with self._connect() as c:
            c.execute("INSERT INTO tasks VALUES (?,?,?,?,?,?)",
                      (task_id, description, "queued", None, now, now))
        self.add_event(task_id, "task.created", {"description": description})

    def update_task(self, task_id, status, result=None):
        with self._connect() as c:
            c.execute("UPDATE tasks SET status=?, result=?, updated_at=? WHERE id=?",
                      (status, json.dumps(result) if result is not None else None, utcnow(), task_id))

    def add_event(self, task_id, event_type, payload):
        with self._connect() as c:
            c.execute("INSERT INTO events(task_id,event_type,payload,created_at) VALUES(?,?,?,?)",
                      (task_id, event_type, json.dumps(payload), utcnow()))

    def get_task(self, task_id):
        with self._connect() as c:
            row = c.execute("SELECT * FROM tasks WHERE id=?", (task_id,)).fetchone()
        if not row:
            return None
        item = dict(row)
        item["result"] = json.loads(item["result"]) if item["result"] else None
        return item

    def events(self, task_id):
        with self._connect() as c:
            rows = c.execute("SELECT * FROM events WHERE task_id=? ORDER BY id", (task_id,)).fetchall()
        return [{**dict(r), "payload": json.loads(r["payload"])} for r in rows]
