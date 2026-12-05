# Autonomous work discovery

AETHER can ask each logical agent to independently identify useful follow-up
work for a stated objective. NEXUS, ATLAS, FORGE, SENTINEL, and ORACLE each
return zero to two structured proposals. Valid proposals are persisted in
SQLite and remain pending until a person approves or rejects them.

## Discover work

```powershell
python main.py --discover-work "Improve AETHER's agent collaboration"
python main.py --list-proposals
```

Each proposal includes its authoring agent, title, self-contained task
description, rationale, priority, status, and (after approval) task ID.
Discovery does not execute the proposed work.

## Human approval

```powershell
python main.py --approve-proposal PROPOSAL_ID
python main.py --reject-proposal PROPOSAL_ID
python main.py --list-tasks
```

Approval creates a normal PENDING task. It does not execute commands, assign
an agent, call external services, spend money, or merge code. Those actions
remain separate and require their own controls.

## Limits and safety

- Each agent can return at most two proposals per discovery run.
- Invalid output from one agent is recorded as a failure and does not prevent
  other agents from proposing work.
- Proposals are model-generated suggestions, not verified requirements.
- A human must review and approve each proposal before it becomes a task.
- Discovery currently runs synchronously against the configured providers.
- This is not yet a continuously running background agent loop.
