# AETHER task memory

The first persistent coordination layer uses SQLite and Python's standard
library. The database is local to the device by default at
`./data/aether.db`; it is ignored by Git.

## Stored records

- **Tasks:** title, description, assigned logical agent, status, priority,
  timestamps, result, and error.
- **Messages:** project, sender, recipient, message type, optional task link,
  content, status, and timestamp.
- **Artifacts:** task link, name, media type, content, and timestamp.

## Inspecting a run

Every swarm objective receives a parent task ID. Worker tasks are linked to
that parent. Planning output, reviews, and the final response are stored as
artifacts; agent-to-agent handoffs are stored as messages.

Use the CLI to inspect a complete run:

```powershell
python main.py --list-tasks
python main.py --show-task TASK_ID
```

The task bundle includes the parent task, its child tasks, messages, and
artifacts. Output is JSON, so it can also be redirected to a file for later
inspection or archival.

## Task states

`PENDING → ASSIGNED → RUNNING → REVIEW → COMPLETED`

A swarm run ends in `REVIEW_APPROVED`, not `COMPLETED`: a model reviewer
approved the work, but nothing was mechanically verified. `COMPLETED` is
left for a person or a future verification step.

Other supported states are `FAILED`, `BLOCKED`, and `NEEDS_REVISION`.
Transitions are checked by `TaskStore`; completed tasks are terminal in this
initial implementation. Failed tasks may be returned to pending for an
intentional retry.

## Important boundaries

This is a local persistent store, not distributed synchronization. Multiple
devices will need an authenticated sync protocol, conflict handling, and
encryption before sharing a database across a network. Do not expose the SQLite
file directly over the internet.
