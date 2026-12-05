# AETHER SWARM coordinator

The MVP coordinator turns one objective into a small, bounded collaboration
cycle. It uses logical roles, not five permanently running model instances.

## Execution cycle

1. **NEXUS plans:** asks the selected provider for a JSON plan containing two
   to five bounded work packages.
2. **ATLAS and FORGE work:** validates each assignment, stores it in SQLite,
   and runs independent work packages concurrently up to
   `AETHER_MAX_CONCURRENT_TASKS`.
3. **Shared workspace:** task records, messages, and worker artifacts are
   persisted locally. Each result is linked to its task.
4. **SENTINEL validates:** reviews the collected evidence and identifies
   unsupported claims, gaps, and risks.
5. **ORACLE challenges:** independently reviews assumptions and alternatives.
6. **NEXUS synthesizes:** produces the final answer while preserving failures,
   disagreements, and unresolved concerns.

## Provider routing

The coordinator defaults to Ollama. A caller can provide a per-agent mapping,
for example `{"ATLAS": "openai", "FORGE": "ollama"}`. A role is independent of
the provider that executes it. Routing is explicit: provider failures do not
silently send prompts or private data to another provider.

## Limits and boundaries

- Plans are limited to five worker tasks.
- Concurrency is bounded by `AETHER_MAX_CONCURRENT_TASKS`.
- Retries are bounded by `AETHER_MAX_RETRIES`, use exponential backoff, and
  happen only for failures marked safe to retry. Cloud timeouts are not
  retried, because the request may already have been billed.
- Only a review whose first line is `VERDICT: PASS` yields `REVIEW_APPROVED`.
- The coordinator only asks models for text; it does not execute generated
  shell commands, code, browser actions, or external transactions.
- API credentials remain in local environment variables.
- Paid API adapters retain their explicit opt-in gate.
- The local SQLite store is not a multi-device synchronization service.
- A model's self-reported PASS is a review opinion, not proof that code ran or
  external sources were verified. Independent tests and evidence are still
  required.

## CLI

Run one complete objective:

```bash
python main.py --run-objective "Research a free-first architecture for AETHER"
```

Choose one provider for every agent:

```bash
python main.py --run-objective "Draft an implementation plan" --provider ollama
```

Choose a model per agent with a routes file:

```bash
python main.py --run-objective "Draft a plan" --routes agents.example.json
```

Agents not listed use `--provider`. Each provider needs an OpenAI-style
`/chat/completions` API. Remote ones need `"free": true` or the paid API gate;
`free` is your own statement and is not checked. Prompts, including other
agents' output, are sent to every remote provider you route to. Put key
**variable names** in the file, never keys.
