# AETHER SWARM — Initial Technical Audit

**Audit target:** `architecture/provider-foundation`  
**Audited commit:** `b2600dfb5052a3d8640a1240fd069dd5bc5484c2`  
**Base commit:** `86f2392fe36f50e6d441ea5e0f13c3fba06ce97b`  
**Pull request:** [#1](https://github.com/shahid4928abc-tech/De-Centralised-AI/pull/1)  
**Audit branch:** `review/initial-technical-audit`

## Executive assessment

The current branch is a useful **local, single-machine orchestration foundation**. It establishes provider-neutral request/response types, explicit provider selection, five logical roles, a bounded plan/work/review/synthesis cycle, SQLite persistence, a CLI, and a mocked unit-test suite.

It is **not yet a distributed multi-model swarm**. The current implementation has no shared network workspace, no inter-device synchronization, no live web-account bridge, no durable message delivery protocol, and no evidence-backed validation engine. Those are future milestones, not capabilities that should be implied by the current MVP.

**Recommendation:** keep the foundation and evolve it in small, testable stages. Do not merge on the assumption that the project already supports independent cross-provider collaboration or hard spending limits. The most urgent next work is safety/correctness around completion claims, configuration and provider operations, followed by a real shared-workspace service.

## Findings

### P0 — Do not represent the configured API budget as a spending cap

**Evidence:** `aether/providers/openai_api.py`, `anthropic_api.py`, and `xai_api.py` each check `AETHER_ALLOW_PAID_APIS` and whether `AETHER_API_BUDGET_USD > 0`. They do not calculate request cost, accumulate spend, reserve budget before a call, or stop at a cumulative limit. `Settings.api_budget_usd` is loaded in `aether/core/config.py`, but the adapters read the environment directly.

**Impact:** a positive value is only an activation gate. It cannot guarantee a maximum charge. Concurrent requests would also require atomic budget reservation to avoid overspending.

**Recommendation:**
1. Rename the current setting/documentation to an explicit activation threshold or keep paid providers disabled.
2. Before enabling paid providers for routine use, implement a persistent usage ledger with provider/model, input/output usage, pricing version, estimated cost, timestamp, and task ID.
3. Reserve estimated maximum cost atomically before dispatch; reconcile actual usage afterward.
4. Enforce per-request, per-provider, daily and total limits. Fail closed if usage or pricing is unknown.
5. Add tests for concurrent reservations, provider errors, missing usage, malformed configuration and limit exhaustion.

### P0 — A model-authored PASS is not independent validation

**Evidence:** `SwarmCoordinator._review()` asks SENTINEL to begin with `VERDICT: PASS` or `VERDICT: REVISE`. `run()` marks successful worker tasks and the parent objective complete when the returned text contains `VERDICT: PASS` and no worker failed. No test runner, source verifier, schema checker or external evidence collector is invoked by this decision.

**Impact:** a model can approve unsupported work simply by emitting the expected phrase. The documentation acknowledges this limitation, but the status name `COMPLETED` can still be misread as mechanically verified.

**Recommendation:**
1. Separate `review_opinion` from `verification_status`.
2. Make deterministic checks produce structured evidence (exit code, command, timestamp, environment, artifact digest).
3. Require task-specific verification policies before a task can be marked verified.
4. Preserve model review as advisory input, not as proof of execution.
5. Consider statuses such as `REVIEW_APPROVED` and `VERIFIED` rather than treating them as equivalent.

### P1 — The current CLI does not create cross-provider diversity by default

**Evidence:** `main.py` maps every logical role to the same `--provider` value. The coordinator's Python API accepts `provider_by_agent`, but the CLI has no per-role configuration. The default is Ollama.

**Impact:** five role prompts can be five calls to one model/provider. Role separation is useful, but it is not the same as independent model diversity.

**Recommendation:** add a validated per-agent routing configuration (for example, environment/config file mapping NEXUS, ATLAS, FORGE, SENTINEL and ORACLE to provider/model pairs). Display the resolved route before execution. Keep provider selection explicit and never silently fall back.

### P1 — Manual import is not yet a complete collaboration workflow

**Evidence:** `ManualImportProvider.generate()` deliberately raises and `import_contribution()` accepts user-supplied text. The coordinator calls `router.generate()` for every role, so selecting `manual` as a coordinator provider cannot complete a normal run.

**Impact:** manual contributions can be represented as responses, but there is no coordinator pause/resume protocol that creates a task, waits for a human to paste an external model response, attaches it to the correct task, and resumes review/synthesis.

**Recommendation:** implement a persisted `WAITING_FOR_CONTRIBUTION` state, a contribution record with source/provider label and provenance, an import command/API, and a resume operation. Do not automate browser sessions or bypass provider access controls.

### P1 — Retry policy can duplicate billable requests

**Evidence:** `SwarmCoordinator._call()` retries immediately after any unsuccessful response. There is no backoff, retry classification, request idempotency key, or explicit distinction between transient failures and permanent errors.

**Impact:** a timeout after a provider accepted a request can cause a second billable request. Invalid credentials or malformed requests may be retried unnecessarily.

**Recommendation:** classify retryable failures, add bounded exponential backoff with jitter, propagate request IDs where supported, and record every attempt. For providers without idempotency support, make duplicate-call risk explicit.

### P1 — SQLite is local persistence, not a distributed shared workspace

**Evidence:** `TaskStore` opens a local SQLite connection for each operation. The schema stores tasks, messages and artifacts, but no remote API, synchronization protocol, node identity, event cursor, conflict policy or message acknowledgement mechanism exists.

**Impact:** multiple devices cannot safely share live task state simply by pointing them at the same SQLite file over a network.

**Recommendation:** retain SQLite for the single-node MVP. For multi-device collaboration, introduce a service boundary with authenticated node identities, append-only events, durable message IDs, acknowledgements, idempotent consumers, conflict handling, and encrypted transport. Do not expose the SQLite file directly over a network.

### P1 — The test suite proves orchestration logic, not live provider compatibility

**Evidence:** the 19-test GitHub Actions run uses fake routers/providers, manual-import test data, and temporary SQLite databases. Paid API tests verify that calls are blocked when disabled. No real Ollama, OpenAI, Anthropic or xAI requests are made.

**Impact:** green CI does not prove API schemas, authentication, model availability, rate-limit behaviour, usage parsing or live Ollama compatibility.

**Recommendation:** keep deterministic mocked CI as the default. Add opt-in integration tests, separately labelled and disabled by default, that use explicitly supplied credentials or a local Ollama instance. Never make paid live calls in ordinary CI.

### P2 — Operational observability is thin

**Evidence:** the coordinator persists messages and artifacts, but there is no structured run record for provider/model, duration, token usage, attempt count, failure category, cost estimate, or trace correlation across the complete objective.

**Recommendation:** add a run ID and structured event records. Record provider, model, agent, task, timestamps, latency, usage, retry count and outcome. Redact credentials and sensitive prompt content from ordinary logs.

### P2 — Configuration validation should be centralized

**Evidence:** `Settings.from_env()` parses numeric environment variables directly and the provider adapters independently read paid API flags and budget values from `os.environ`.

**Impact:** configuration is split across settings and adapters; malformed values may fail late, and injected `Settings` objects do not fully control adapter behaviour.

**Recommendation:** parse and validate all configuration once at startup, inject a typed immutable provider configuration into adapters, and fail with actionable errors before starting a run.

## What is already solid

- Provider-neutral `ModelRequest`, `ModelResponse` and `ModelProvider` contract.
- Explicit provider registry and no silent cross-provider fallback.
- Logical agent identity is separate from provider identity.
- Bounded worker plan size and configurable concurrency.
- Task, message and artifact persistence with parent-child task relationships.
- Paid API adapters are disabled by default.
- Model-generated commands and external actions are not executed.
- The documentation is candid that SQLite is local and model-authored PASS is not proof.
- The 19-test suite provides a useful deterministic starting point for regression tests.

## Recommended roadmap

### Phase 1 — Make the local MVP trustworthy

1. Clarify status semantics: model review versus deterministic verification.
2. Centralize typed configuration and validation.
3. Improve retry classification, backoff and attempt logging.
4. Add tests for concurrency, malformed provider responses, worker exceptions, persistence recovery and status transitions.
5. Keep paid APIs disabled until a real budget ledger is implemented.

**Exit criteria:** all deterministic tests pass; completion claims are backed by explicit evidence; provider errors are classified and auditable.

### Phase 2 — Make cross-model collaboration practical

1. Add per-agent provider/model routing in configuration and CLI.
2. Implement manual contribution pause/import/resume.
3. Store provenance for every contribution (provider label, model label if known, source type, timestamp, task ID).
4. Add review records that preserve disagreements rather than collapsing them into one answer.
5. Add opt-in provider integration tests.

**Exit criteria:** one objective can use different configured providers, accept a manually supplied web-account contribution, and retain provenance throughout synthesis.

### Phase 3 — Introduce a real shared workspace

1. Define a versioned event/message schema.
2. Add authenticated node identity and authorization scopes.
3. Add a service API; keep local SQLite as a node cache or single-node backend.
4. Implement durable delivery, acknowledgements, deduplication and replay.
5. Add encrypted transport, audit events, backups and recovery tests.

**Exit criteria:** two authorized devices can exchange tasks and contributions without sharing a database file or depending on one model provider.

### Phase 4 — Add controlled execution and dashboard

1. Add a permissioned tool registry with read-only defaults.
2. Require explicit approval for writes, code execution and external transactions.
3. Execute code only in isolated, resource-limited sandboxes.
4. Add a dashboard for runs, agents, events, artifacts, costs and approvals.
5. Add emergency stop and per-node resource limits.

**Exit criteria:** every consequential action is authorized, bounded, logged and recoverable.

## Suggested immediate next PR

Create a small hardening PR rather than starting a large distributed rewrite. Prioritize:

1. Configuration injection and validation.
2. Retry classification and backoff.
3. Explicit review-versus-verification status.
4. Tests covering those behaviours.

Do not implement a cloud sync service, browser automation or autonomous code execution in the same PR.

## Test evidence available at audit time

The repository's reported GitHub Actions run executed:

```bash
python -m unittest discover -s tests -v
```

Result: **19 tests passed** (Python 3.11.18, Ubuntu runner, reported runtime 0.261 seconds).

These tests are mocked/local. They do not make real calls to Ollama, OpenAI, Anthropic or xAI. The test suite uses fake provider/router responses, manual-import fixtures, and temporary SQLite databases.

## Scope and limitations

This is a code-and-documentation review of the branch at the commit recorded above. It is not a live-provider integration test, penetration test, formal security audit, or multi-device reliability test. Findings should be rechecked if the branch changes.
