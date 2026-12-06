# De-Centralised-AI

**AETHER — Swarm of Minds**

A local-first, provider-independent framework for coordinating multiple logical
AI agents around shared objectives.

## Current foundation

- Provider-neutral request and response contract
- Local Ollama adapter
- Manual contribution import for web-only AI accounts
- Optional OpenAI, Anthropic, and xAI API adapters
- Explicit provider registry and routing
- Five logical agent roles: NEXUS, ATLAS, FORGE, SENTINEL, and ORACLE
- Multi-agent coordinator: plan, parallel work, independent review, synthesis
- SQLite task, message, and artifact persistence
- Task-state transition validation
- Recipient-addressed mailbox with atomic claims and duplicate relay protection
- Agent-generated work proposals with human approval before task creation
- Bounded workspace tool runtime for reading, writing, compiling, and testing project files
- Persistent dynamic specialist profiles with per-agent workspace capabilities
- Authenticated remote worker nodes with TLS required for non-loopback binds
- Cross-node agent mailbox relay with idempotent message delivery and recipient-scoped acknowledgements
- Scoped shared-knowledge records with immutable IDs, provenance, expiry, and authenticated peer replication
- Deterministic model-quality benchmark and optional ChatGPT baseline gate
- Manual ChatGPT contribution import for tasks that should use ChatGPT instead
- CLI for provider checks, prompts, task management, workspace execution, and remote dispatch
- Initial unit tests and GitHub Actions test workflow
- Secret-safe configuration; paid APIs disabled by default

## Quick start

1. Install Python 3.10 or newer.
2. Install and start [Ollama](https://ollama.com/), then pull a model such as
   `qwen3:4b-instruct-2507-q4_K_M`.
3. Copy `.env.example` to `.env` and adjust local settings if needed.
4. Run:

```bash
python main.py --health
python main.py --prompt "Explain the role of NEXUS in AETHER."
python main.py --run-objective "Research a free-first architecture for AETHER"
python main.py --discover-work "Improve AETHER's collaboration capabilities"
python main.py --list-proposals
python main.py --create-task "Research provider options"
python main.py --list-tasks
python -m unittest discover -s tests -v
```

Review proposed work before accepting it:

```bash
python main.py --approve-proposal PROPOSAL_ID
python main.py --reject-proposal PROPOSAL_ID
```

To assign a task, copy its task ID from the create-task output:

```bash
python main.py --assign-task TASK_ID --agent ATLAS
```

The initial version uses Python's standard library and does not require cloud
API keys. Cloud adapters are opt-in. The paid API activation flags are not yet
a complete usage meter or hard spending cap; keep paid APIs disabled until
provider-specific cost tracking is implemented.

## Architecture

- [Provider architecture](docs/provider-architecture.md)
- [Provider setup](docs/provider-setup.md)
- [Agent routing](docs/agent-routing.md)
- [Task memory and run inspection](docs/task-memory.md)
- [Agent mailbox](docs/agent-mailbox.md)
- [Autonomous work discovery](docs/autonomous-discovery.md)
- [Swarm coordinator](docs/swarm-coordinator.md)
- [Workspace agent runtime](docs/agent-runtime.md)
- [Distributed worker nodes and shared knowledge replication](docs/distributed-workers.md)
- [Model quality policy](docs/model-quality.md)

## Workspace agents

Create a persistent specialist profile, assign a task, and run it with bounded workspace tools:

    python main.py --create-agent PYTHON_ENGINEER --agent-title "Python Engineer" --agent-mission "Build and test Python tools." --agent-instructions "Inspect before editing; test changes." --agent-capabilities workspace.read,workspace.write,workspace.execute
    python main.py --create-task "Create a utility" --description "Create a small Python utility and tests."
    python main.py --assign-task TASK_ID --agent PYTHON_ENGINEER
    python main.py --workspace-task TASK_ID --agent PYTHON_ENGINEER
    python main.py --schedule --workspace-mode --allow-workspace-execution
    python main.py --show-task TASK_ID

Python execution requires the operator's --allow-workspace-execution flag and a configured OS sandbox. On the current Windows setup, AETHER uses Ubuntu WSL2 with bubblewrap: only the workspace is writable, the runtime is read-only, and network access is isolated. You can also run ChatGPT-generated files without invoking a local LLM:

    python main.py --sandbox-compile . --allow-workspace-execution
    python main.py --sandbox-tests --sandbox-test-path tests --allow-workspace-execution
    python main.py --sandbox-run main.py --allow-workspace-execution

See the runtime guide for the security boundary and setup.

## Distributed workers

Start a local authenticated worker with:

    python main.py --serve-worker --worker-host 127.0.0.1 --worker-port 8766

Dispatch tasks to it with --dispatch-remote and relay agent messages through the authenticated remote mailbox client. Non-loopback workers require TLS, and each node keeps its own database and workspace. See the distributed worker guide.

## Model quality

Run the deterministic comparison against the bundled GPT-6 ChatGPT baseline:

    python main.py --benchmark --benchmark-provider ollama --benchmark-model qwen3:4b-instruct-2507-q4_K_M

Set AETHER_REQUIRE_MODEL_BENCHMARK=true in .env to block Ollama requests unless the exact model passes the limited baseline. This smoke suite is not a general intelligence ranking. ChatGPT consumer accounts are not called automatically; use the manual contribution import workflow when ChatGPT is the selected model.

## Security notes

- Never commit `.env` files or API keys.
- Paid APIs are disabled by default.
- Do not enable paid APIs until you intentionally configure credentials and
  implement spending controls appropriate to your account.
- Web-account contributions can be imported manually; this project does not
  bypass provider access controls.
- The SQLite database is local and must not be exposed directly over a network.
- Model output is data, not permission to execute commands or take external
  actions.
- Workspace file access is confined by application-level path checks.
- On the configured Windows machine, Python execution uses WSL2 bubblewrap
  namespaces with a read-only runtime, a single writable workspace, and no
  network. Execution fails closed if the sandbox backend is unavailable.
- The WSL namespace is defence-in-depth, not a separate VM; inspect generated
  code and outputs before approving task completion.
- Remote worker nodes require bearer-token authentication; non-loopback binds
  require TLS. Do not expose them directly to the public internet.
- Agent-generated proposals require human approval before becoming tasks.


## Assigned agent execution

After approving a proposal or creating a task, assign it to a worker and
explicitly start execution:

```powershell
python main.py --assign-task TASK_ID --agent ATLAS
python main.py --work-task TASK_ID --agent ATLAS
python main.py --show-task TASK_ID
```

Worker output is saved and moved to REVIEW, not automatically marked complete.
See [assigned agent execution](docs/assigned-agent-execution.md).


## Agent-to-agent collaboration

ATLAS and FORGE can exchange one bounded help request and response through
the persistent mailbox during assigned-task execution. The requesting worker
integrates the peer response before submitting its result to review. See
[agent collaboration](docs/agent-collaboration.md).


## Dependency-aware task scheduler

The scheduler prioritizes pending tasks, balances them across ATLAS and FORGE,
and runs independent work concurrently. Dependencies are persisted and cycle
checked. A dependent task waits until its prerequisite is explicitly approved
and completed. See [scheduler documentation](docs/scheduler.md).


Successful scheduled worker results are independently checked by SENTINEL.
A passing review moves a task to REVIEW_APPROVED, but only an explicit human
completion action makes it COMPLETED and unlocks dependent tasks. Manually
executed tasks can be reviewed with `--review-task TASK_ID`.
