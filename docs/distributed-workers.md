# Distributed worker nodes

AETHER can expose a worker node that accepts authenticated tasks over HTTP. The node executes tasks using its own local model provider, workspace, dynamic agent profiles, and SENTINEL review. The master can dispatch a task to a worker URL.

## Start a local worker

Create a long random token and keep it private:

    $env:AETHER_WORKER_TOKEN = python -c "import secrets; print(secrets.token_urlsafe(48))"
    python main.py --serve-worker --worker-host 127.0.0.1 --worker-port 8766

The worker's **AETHER_WORKER_ALLOW_EXECUTION** setting defaults to false. The remote caller cannot override it. Keep it false unless the worker operator deliberately enables code execution.

## Dispatch a task

In another terminal, use the same token in the dispatching process:

    $env:AETHER_WORKER_TOKEN = "the-same-private-token"
    python main.py --dispatch-remote http://127.0.0.1:8766 --remote-agent FORGE --remote-title "Review API design" --remote-description "Inspect the API requirements and produce a design review."

The task is persisted on the worker machine. The response includes its worker-side task ID, result, and SENTINEL review. It is not automatically marked COMPLETED.

Every dispatch uses an idempotency request ID. The client generates one when omitted; pass the same value with `--remote-request-id` when retrying a dispatch after a timeout or lost response. Reusing the same ID with a different task payload is rejected. The worker atomically claims a new remote task, so duplicate requests cannot start a second execution.

    python main.py --dispatch-remote https://worker.example:8766 --remote-task-status TASK_UUID

The status endpoint is authenticated and returns the current state, assigned agent, last update, result, or error. A duplicate request received while the original task is pending or running returns HTTP 202 with the existing task ID and state. Poll that task ID to follow progress.

## Cross-node agent messaging

Worker nodes can also relay messages into another node's persistent agent
mailbox. This lets independent AETHER instances exchange bounded tasks,
findings, questions, reviews, and handoffs without sharing their SQLite files.

A small Python client can send and receive a message:

```python
from aether.distributed.client import RemoteWorkerClient

peer = RemoteWorkerClient("https://worker.example:8766", token)
sent = peer.send_message(
    sender="NODE_A/NEXUS",
    recipient="FORGE",
    message_type="TASK",
    content="Review the proposed distributed knowledge protocol.",
)
message = peer.claim_message(sent["message_id"], "FORGE")
# Process the message locally, then acknowledge it.
peer.acknowledge_message(sent["message_id"], "FORGE")
```

The receiver can inspect its pending messages with `get_inbox("FORGE")`.
Message IDs are stable UUIDs: retrying the same message is idempotent, while
reusing an ID with different content is rejected. Claims and acknowledgements
are restricted to the intended recipient. All relay and inbox operations use
the worker bearer token; non-loopback traffic still requires HTTPS/TLS.

This is a message relay, not shared storage or automatic task replication.
Each node retains its own task database, workspace, and artifacts. Message
content is untrusted input and must not grant execution permissions or bypass
the receiving node's approval controls.

## Shared knowledge replication

Knowledge records are stored locally in SQLite and can be replicated to a
peer over the authenticated worker API. Records are immutable by UUID: a retry
with the same ID and same content is safe, while a different payload using
that ID is rejected. Each receiving node keeps its own copy and records the
original source node and agent.

Create a local record and replicate it:

```python
from aether.memory.task_store import TaskStore
from aether.distributed.client import RemoteWorkerClient

store = TaskStore("./data/aether.db")
entry = store.add_knowledge(
    subject="Provider routing policy",
    content="Agents use their explicitly configured model provider.",
    namespace="architecture",
    source_node="LAPTOP_A",
    source_agent="NEXUS",
    confidence=0.95,
)
peer = RemoteWorkerClient("https://worker.example:8766", token)
peer.sync_knowledge([entry])

# Pull peer records into this node's local SQLite store.
peer.pull_knowledge(store, namespace="architecture", project_id="aether")

# One bounded push-and-pull round in a single call.
peer.sync_store(store, namespace="architecture", project_id="aether")
```

Knowledge can move in either direction: `sync_knowledge` publishes a bounded
list of local records, while `pull_knowledge` imports peer records into a
local TaskStore. `sync_store` performs one bounded push-and-pull round.
These operations preserve UUIDs and provenance, so repeating them is safe
and does not create duplicate records. Read remote records
without importing them with
`peer.list_knowledge(namespace="architecture", project_id="aether")`.
Queries are bounded to 500 records and can filter by namespace and creation
time. Entries can include an ISO-8601 expiry timestamp; expired entries are
excluded from retrieval. Replication preserves the knowledge UUID and
provenance, while the receiving node records its own local receipt time.

Knowledge is shared project data, not verified truth. Confidence is advisory,
source identity is supplied by the authenticated peer, and imported content
must be treated as untrusted model input. The API does not execute instructions
inside knowledge records or automatically inject them into model prompts.
Operators should review content and configure network trust deliberately.

## Network deployment

- Non-loopback worker binds require a TLS certificate and private key.
- Remote clients reject plain HTTP for non-loopback addresses.
- Task requests are limited to 32 KiB; title, description, and agent identifiers have separate length limits.
- Bearer authentication is checked before the request body is read.
- Each connection has a 10-second socket timeout, and the server caps concurrent HTTP connections based on the configured worker concurrency.
- The public `/health` endpoint intentionally does not require authentication and reveals only service health.
- Use a VPN or private network in addition to TLS and a strong random token.
- Do not expose the worker port directly to the public internet.
- Register dynamic specialist profiles on the worker machine before dispatching work to them.
- Each worker has its own SQLite database, workspace, models, and artifacts. The authenticated mailbox relays messages only; it does not provide shared storage or automatic cross-node task synchronization.

Example TLS server:

    python main.py --serve-worker --worker-host 0.0.0.0 --worker-port 8766 --worker-cert .\certs\worker.crt --worker-key .\certs\worker.key

The private key must remain secret. The remote URL must use **https://**.
