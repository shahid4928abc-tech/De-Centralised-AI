# Assigned Agent Execution

Approved or manually created tasks can be assigned to a worker and executed
through its configured model provider. Execution is explicit and single-claim:
the task store atomically changes ASSIGNED to RUNNING only when the requested
agent matches the assigned agent. A second worker invocation cannot claim it.

Example:

```powershell
python main.py --assign-task TASK_ID --agent ATLAS
python main.py --work-task TASK_ID --agent ATLAS
python main.py --show-task TASK_ID
```

The worker's generated response is stored as `worker-result.md`, recorded as
a FINDING message to NEXUS, and moves the task to REVIEW. A provider failure
moves the task to FAILED. A reviewer or human must decide whether the result
is acceptable; execution does not automatically mark work complete.

Only ATLAS and FORGE are worker roles in this iteration. The execution loop
does not run shell commands, edit files, invoke external tools, or perform
account or financial actions. Task descriptions are treated as untrusted
instructions. Real inference requires a configured provider and available
model; unit tests use a deterministic fake provider.
