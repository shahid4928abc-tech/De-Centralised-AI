# Per-agent model routing

AETHER separates an agent's role from the model provider that executes its
requests. The five logical roles can therefore use different models while
sharing the same task store and coordinator.

## Local Ollama example

The checked-in `agents.example.json` is a starting point. It routes the roles
to two model names served by one local Ollama instance:

- NEXUS, ATLAS, and ORACLE use `qwen3:4b-instruct-2507-q4_K_M`
- FORGE and SENTINEL use `llama3.2:3b`

Install and start Ollama separately, then make sure each configured model is
available. For example:

```powershell
ollama pull qwen3:4b-instruct-2507-q4_K_M
ollama pull llama3.2:3b
```

Ollama's OpenAI-compatible endpoint is expected at
`http://127.0.0.1:11434/v1`. If your Ollama server uses another address,
change `base_url` in your own routing JSON.

Run the swarm with:

```powershell
python main.py --run-objective "Research and design the next AETHER milestone" --routes agents.example.json
```

The CLI prints the provider selected for each agent to standard error. The
objective result and task identifier are printed as JSON. Task records and
artifacts are persisted in the configured SQLite database.

## Use a different model layout

Copy `agents.example.json` to a separate local file and edit the `providers`
and `agents` objects. Each provider entry requires:

- `base_url`: the service's OpenAI-compatible API base URL
- `model`: a model name understood by that service
- `key_env`: optional environment-variable name containing an API key
- `free`: optional operator assertion that the endpoint cannot bill you

Do not put API keys in JSON. Put them in your local `.env` file or environment.
Do not commit secrets.

Local HTTP is accepted only for loopback addresses. Remote endpoints must use
HTTPS. Provider response bodies are capped at 2 MiB, and HTTP error details are capped at 2,000 bytes to bound memory use when endpoints misbehave. Remote providers are blocked unless the operator marks an endpoint
`free: true` or explicitly enables paid APIs with
`AETHER_ALLOW_PAID_APIS=true` and a positive `AETHER_API_BUDGET_USD`.

**Important:** `free: true` is not verified by AETHER. It is an operator
assertion. The budget setting is only an activation threshold, not a billing
meter or hard spending cap. Keep paid APIs disabled until provider-specific
usage tracking and spending limits exist.

## What the integration test proves

The HTTP integration test runs the full coordinator against a local mock
OpenAI-compatible server. It verifies that all five logical roles reach their
configured model routes and that planning, worker execution, review, and
synthesis complete.

It does not prove that a real model is installed, that a live provider is
reachable, or that model-generated work is factually correct. A live Ollama
run is still required after the local model service is installed and started.
