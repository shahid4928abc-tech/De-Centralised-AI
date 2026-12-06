# Agent-to-Agent Collaboration

An assigned worker can request one bounded peer contribution during execution.
ATLAS and FORGE are the worker roles. The peer receives a mailbox HELP_REQUEST,
claims it, generates a response, and sends a HELP_RESPONSE back. The original
worker claims that reply and performs one integration pass before submitting
its result to NEXUS.

The collaboration flow is deliberately bounded:

1. Worker produces initial findings and optionally requests one peer.
2. The coordinator validates that the peer is the other worker role.
3. The request is persisted and claimed through the SQLite mailbox.
4. The peer responds; its reply is persisted and claimed by the requester.
5. The original worker integrates the response and submits a final result.
6. NEXUS receives the finding; the task moves to REVIEW.

A peer response is advice, not authority. Neither agent can trigger shell
commands, modify files, invoke external tools, or perform external actions.
Task text and peer messages are treated as untrusted content. SENTINEL or a
human must still review the result; collaboration does not mark tasks complete.

The current version supports at most one peer request and one integration pass
per task. Both messages and peer artifacts are retained in task history.
