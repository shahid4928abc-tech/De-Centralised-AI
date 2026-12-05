# De-Centralised-AI

**AETHER — Swarm of Minds**

A local-first, provider-independent framework for coordinating multiple logical
AI agents around shared objectives.

## Current foundation

- Provider-neutral request and response contract
- Local Ollama adapter
- Manual contribution import for web-only AI accounts
- Explicit provider registry and routing
- Environment-based settings with cloud spending disabled by default
- Secret-safe `.gitignore` and `.env.example`
- Minimal CLI health check and prompt runner

## Quick start

1. Install Python 3.10 or newer.
2. Install and start [Ollama](https://ollama.com/), then pull a model such as
   `qwen3:4b`.
3. Copy `.env.example` to `.env` and adjust local settings if needed.
4. Run:

```bash
python main.py --health
python main.py --prompt "Explain the role of NEXUS in AETHER."
```

The initial version uses Python's standard library and does not require cloud
API keys. Cloud provider integrations will remain opt-in and must have explicit
budget limits.

## Architecture

See [docs/provider-architecture.md](docs/provider-architecture.md).

## Security notes

- Never commit `.env` files or API keys.
- Do not enable cloud APIs until you intentionally configure credentials and
  spending limits.
- Web-account contributions can be imported manually; this project does not
  bypass provider access controls.
- Model output is data, not permission to execute commands or take external
  actions.
