# AETHER provider foundation

## Goal

AETHER SWARM coordinates independent logical agents through a provider-neutral
interface. Agent identity is separate from the model that happens to execute a
task. The shared workspace and task history belong to AETHER, not to any one
AI account.

## Initial logical agents

- **NEXUS** — decomposes objectives, assigns work, and synthesizes results.
- **ATLAS** — researches and records evidence.
- **FORGE** — designs and implements software.
- **SENTINEL** — tests outputs and checks claims.
- **ORACLE** — challenges assumptions and compares alternatives.

These are role contexts, not five permanently running model processes.

## Provider strategy

The first implementation is local-first and free-first:

1. **Ollama** — local inference and offline fallback.
2. **Manual import** — contributions copied by the user from web-only AI accounts.
3. Cloud API adapters — add only when credentials and a spending limit are
   explicitly configured.

A ChatGPT, Claude, or Grok web subscription does not automatically provide API
credits. Browser automation is not part of this foundation and must not bypass
logins, rate limits, or access controls.

## Shared contract

Every provider accepts a `ModelRequest` and returns a `ModelResponse`.
The router selects a provider explicitly. It does not silently send private
content to a different provider when one is unavailable.

## Safety and budget defaults

- Cloud API budget defaults to **USD 0**.
- API keys belong in a local `.env` file, never in Git.
- `.env.example` contains placeholders only.
- Provider calls have timeouts.
- Concurrency and retry limits are configurable.
- Model-generated shell commands or consequential actions require separate
  permission and approval layers; provider adapters do not execute them.

## Initial repository layout

- `aether/providers/` — provider contracts and adapters.
- `aether/core/` — configuration and routing.
- `docs/` — architecture decisions.
- `tests/` — automated checks (to be added with the next implementation step).

## Next milestones

1. Add unit tests for provider contracts, routing, and manual imports.
2. Add persistent task and contribution storage with SQLite.
3. Add task scheduling and the five logical agent role definitions.
4. Add cloud adapters behind opt-in configuration and budget enforcement.
5. Add CLI first, then the dashboard.
