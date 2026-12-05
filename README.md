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
- Environment-based settings with paid APIs disabled by default
- Secret-safe `.gitignore` and `.env.example`
- Minimal CLI health check and prompt runner
- Initial unit tests and GitHub Actions test workflow

## Quick start

1. Install Python 3.10 or newer.
2. Install and start [Ollama](https://ollama.com/), then pull a model such as
   `qwen3:4b`.
3. Copy `.env.example` to `.env` and adjust local settings if needed.
4. Run:

```bash
python main.py --health
python main.py --prompt "Explain the role of NEXUS in AETHER."
python -m unittest discover -s tests -v
```

The initial version uses Python's standard library and does not require cloud
API keys. Cloud adapters are opt-in. The activation variables are not yet a
complete usage meter or hard spending cap; keep paid APIs disabled until
provider-specific usage tracking is implemented.

## Architecture

- [Provider architecture](docs/provider-architecture.md)
- [Provider setup](docs/provider-setup.md)

## Security notes

- Never commit `.env` files or API keys.
- Paid APIs are disabled by default.
- Do not enable paid APIs until you intentionally configure credentials and
  implement a spending control appropriate to your account.
- Web-account contributions can be imported manually; this project does not
  bypass provider access controls.
- Model output is data, not permission to execute commands or take external
  actions.
