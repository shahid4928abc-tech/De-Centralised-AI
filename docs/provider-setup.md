# Optional cloud provider setup

AETHER supports local Ollama and user-imported contributions without cloud
credentials. Cloud adapters are optional and disabled by default.

## OpenAI

Set `OPENAI_API_KEY` and `OPENAI_MODEL`. The adapter uses the Responses API
at `/v1/responses` with bearer authentication.

Official reference: https://platform.openai.com/docs/api-reference/responses

## Anthropic

Set `ANTHROPIC_API_KEY` and `ANTHROPIC_MODEL`. The adapter uses the Messages
API at `/v1/messages` with the `x-api-key` and `anthropic-version` headers.

Official reference: https://docs.anthropic.com/en/api/messages

## xAI

Set `XAI_API_KEY` and `XAI_MODEL`. The adapter uses the xAI chat-completions
endpoint at `/v1/chat/completions`.

Official reference: https://docs.x.ai/

## Explicit opt-in

The adapters refuse to send a request unless both conditions are met:

- `AETHER_ALLOW_PAID_APIS=true`
- `AETHER_API_BUDGET_USD` is greater than zero

This is only an activation gate, **not a complete billing meter or hard spending
cap**. The current MVP does not yet calculate provider-specific token costs or
track cumulative spend. Keep paid APIs disabled until a metered budget ledger
and per-provider limits are implemented. A positive value here does not
guarantee that provider charges will stay below that amount.

Do not put real API keys in GitHub. Store them only in a local `.env` file.
Never paste keys into chat or commit them to the repository.
