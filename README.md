# AegisAI

AegisAI turns questions about a synthetic retail business into evidence-backed briefings. FastAPI serves a React console; LangGraph schedules revenue analysis, forecasting, customer scoring and knowledge retrieval. Reports link back to SQL results and source citations.

The console opens a recorded workflow that anyone can explore and download without starting a model call. Recordings are labeled; new live-provider runs require an approved Supabase tester.

## Deploy on Vercel

1. Import the repository from the **repository root** (not `frontend/`). Use the FastAPI preset, Python 3.12 and Node 24. The production branch is `main`; connect it only after the verified runtime commit reaches it. The build uses `uv.lock` for Python and runs `npm run build` for the frontend. Enable Fluid compute and automatic exposure of Vercel System Environment Variables. The checked-in configuration selects Singapore (`sin1`), near the existing database.
2. On the approved **existing Aegis Supabase database**, apply the additive [schema v5 migration](backend/src/aegis/runtime_migration.sql) with a database owner. It adds durable artifact and workflow ID columns without reseeding. The database must already contain the Aegis schemas, checkpoint tables, restricted roles and active dataset; this migration is not a fresh setup script. Keep the admin URL outside Vercel.
3. Add the variables from [.env.example](.env.example) to the intended Vercel environment. Set the Supabase project URL and publishable key for sign-in. Supply three restricted Postgres URLs: read-only business queries, application state and LangGraph checkpoints. Use direct or session-mode connections for the application (which uses session advisory locks), not the transaction pooler. Use only the intended hosted origin if you set `ALLOWED_ORIGINS`; frontend and API normally share an origin.
4. For live model execution, set `EXECUTION_MODE=real_provider` and fill the NVIDIA role model IDs and full endpoint URLs. Knowledge retrieval also needs the existing Qdrant collection and matching NVIDIA embedding/reranking configuration. Set `app_metadata.aegis_tester` to boolean `true` on the approved Supabase Auth user through a trusted admin interface. Do not place provider or database keys in frontend build variables. The default provider limit is 30 requests/minute and 20 calls per run.

## Verify

Open the hosted console anonymously, inspect a recording and download its report. An anonymous `POST /api/runs` should return 401. Check `/health/live` for process liveness and `/health/ready` for database/schema readiness. With an approved tester, verify a non-forecast revenue run reaches completion and produces a downloadable report. The repository's build check covers packaging and the public API; it does not prove hosted workflow delivery.

For a local recordings-only preview, use Node 24 and Python 3.12: run `uv sync --frozen --no-dev`, `npm run build`, then `uv run uvicorn app:app`. The preview does not require provider keys; starting new runs requires a configured database.
