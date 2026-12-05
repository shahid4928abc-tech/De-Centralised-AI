# Dependency-Aware Scheduler

The scheduler dispatches explicitly created or human-approved PENDING tasks.
It prioritizes higher-priority work, balances assignments across ATLAS and
FORGE, and runs independent work concurrently up to
`AETHER_MAX_CONCURRENT_TASKS`.

## Dependencies and review

A task can depend on another task. Dependency edges are persisted in SQLite,
self-dependencies and cycles are rejected, and a dependent task is eligible
only when every prerequisite reaches COMPLETED.

Each successful worker result is automatically reviewed by SENTINEL. A passing
review moves the task to REVIEW_APPROVED; a revision verdict moves it to
NEEDS_REVISION. A human still performs the final completion action. The
scheduler does not treat REVIEW or REVIEW_APPROVED as completion: the task
must be explicitly marked COMPLETED before dependent work becomes eligible.

## CLI

```powershell
python main.py --create-task "Collect requirements" --description "List constraints" --priority 10
python main.py --create-task "Design architecture" --description "Propose design" --priority 8
python main.py --add-dependency DESIGN_TASK_ID --depends-on REQUIREMENTS_TASK_ID
python main.py --schedule --max-tasks 10
python main.py --show-task TASK_ID
python main.py --complete-task TASK_ID
python main.py --schedule --max-tasks 10
```

The scheduler stops when no dependency-ready tasks remain or its dispatch
limit is reached. Failed prerequisites keep downstream tasks pending and are
reported in the blocked list. The scheduler does not approve proposals,
complete human review gates, run shell commands, or perform external actions.


For a task executed manually with `--work-task`, request the same independent
review explicitly with:

```powershell
python main.py --review-task TASK_ID
python main.py --complete-task TASK_ID
```
