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
- CLI for provider checks, prompts, and task management
- Initial unit tests and GitHub Actions test workflow
- Secret-safe configuration; paid APIs disabled by default

## Quick start

1. Install Python 3.10 or newer.
2. Install and start [Ollama](https://ollama.com/), then pull a model such as
   `qwen3:4b`.
3. Copy `.env.example` to `.env` and adjust local settings if needed.
4. Run:

```bash
python main.py --health
python main.py --prompt "Explain the role of NEXUS in AETHER."
python main.py --run-objective "Research a free-first architecture for AETHER"
python main.py --create-task "Research provider options"
python main.py --list-tasks
python main.py --show-task TASK_ID
python -m unittest discover -s tests -v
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
- [Task memory and run inspection](docs/task-memory.md)
- [Swarm coordinator](docs/swarm-coordinator.md)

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

## Per-agent model routing

See [Agent routing](docs/agent-routing.md) for configuring a different model for each logical role and running the swarm with --routes.
