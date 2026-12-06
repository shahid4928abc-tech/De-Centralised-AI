# AETHER agent mailbox

AETHER now has a durable SQLite mailbox for logical agents. Messages are
addressed to one recipient and move through a small delivery lifecycle:

`created → claimed → processed`

If an agent cannot handle a message, it can release it back to `created`.
A message can only be claimed or acknowledged by its intended recipient.
Claims are atomic SQLite updates, so two workers cannot both successfully
claim the same pending message.

## Message identity and duplicate delivery

Relays may supply a stable `message_id`. The database primary key makes
repeated delivery of the same ID idempotent: the first stored message wins
and later copies are ignored. If no ID is supplied, AETHER generates one.

## CLI

```powershell
python main.py --inbox ATLAS
python main.py --claim-message MESSAGE_ID --agent ATLAS
python main.py --complete-message MESSAGE_ID --agent ATLAS
python main.py --release-message MESSAGE_ID --agent ATLAS
```

Messages are data, not trusted instructions. A receiving agent must validate
the sender, task context, and requested action. The mailbox does not grant
tool permissions or authorize external side effects.

## Current limits

This is a local mailbox within one SQLite database. It is not yet a network
protocol and does not synchronize separate AETHER installations. Message
leases, authenticated remote relays, signatures, expiry, and cross-instance
conflict handling are future work. Do not expose the SQLite file directly to
the network.
