# AMAE — Autonomous Multi-Agent Ecosystem

AMAE is a safety-governed multi-agent orchestration platform with 55 specialist profiles, automatic capability matching, parallel specialist execution, persistent task history, and approval gates for consequential external actions.

## MVP foundation
- 55 specialist profiles across nine departments.
- Automatic agent selection from task descriptions.
- Parallel baseline execution and event history.
- FastAPI endpoints for health, agent catalogue, tasks, and policy checks.
- SQLite persistence; Docker deployment configuration.
- Optional Supabase schema with row-level security.
- Deterministic baseline handlers work without an LLM key. These profiles are not 55 independent AI models yet; model/tool integrations are explicit future adapters.

## Run
```bash
python -m venv .venv
# activate the environment, then:
pip install -r requirements.txt
uvicorn amae.api:app --reload
pytest -q
```
API docs: http://127.0.0.1:8000/docs

## Environment
- `AMAE_DATABASE_PATH` (default `./data/amae.db`)
- `AMAE_API_KEY` (required before public deployment)
- `AMAE_CORS_ORIGINS` (comma-separated; configure before adding a browser UI)

## Architecture
Client → FastAPI → Supreme Manager → Capability Matcher → Specialist Registry → Store/Event Log.

## Deployment
Use the included Dockerfile on Railway. Configure `AMAE_API_KEY` as a Railway secret before exposing the service. `supabase/schema.sql` is optional and should only be applied after selecting a Supabase project and reviewing its access and billing settings.

## Safety
No unrestricted shell, filesystem, or network access. Tool adapters must be allowlisted. Email sending, publishing, purchases, account changes, data deletion, and production deployment require explicit human approval. Keep all provider secrets server-side.
