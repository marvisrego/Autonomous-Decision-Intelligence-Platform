# AegisAI: Autonomous Decision Intelligence Platform

A working local analyst console for NovaMart, a fictional retailer operating in the UAE, Saudi Arabia and UK. Business data is synthetic; database queries, numerical analysis and model training are real.

**Current execution mode: deterministic mock planning and judging. No NVIDIA/OpenRouter calls or architecture benchmark results are claimed.** Real provider integration, Qdrant ingestion and public deployment remain outstanding.

![Actual local AegisAI console](./docs/screenshots/local-console.png)

## Working locally

- Versioned PostgreSQL schemas, isolated read-only/application/checkpoint roles and three transactional migrations.
- Reproducible four-year small dataset: 1,000 customers, 200 products, 6,000 orders and 13,745 order items at seed 42. Related payments, returns, shipments, inventory, sessions and tickets reconcile.
- Revenue diagnostics with exact region/category decomposition, monthly charts and SQL lineage.
- Actual forecasting candidates, three chronological validation folds, separate held-out testing, baseline selection and residual-based uncertainty.
- Actual inactivity classifiers with point-in-time features, matured 90-day labels, purged temporal splits, calibration and retention ranking.
- Local MLflow experiments and SHAP explanations for supported selected classifiers.
- Parallel LangGraph workers, PostgreSQL checkpoints, selective retry, optional partial results and checkpoint resume.
- Live durable event replay, inspectable graph/evidence, history, dark/light themes, mobile navigation and HTML/CSV/JSON downloads.

## Windows setup without Docker

Python 3.12 and Node 22.14 or later compatible Node 22 are required. Run from the repository root:

~~~powershell
py -3.12 -m venv .venv
.venv/Scripts/python.exe -m pip install --require-hashes -r requirements/local.lock
.venv/Scripts/python.exe -m pip install --no-deps -e .
Copy-Item .env.example .env
.venv/Scripts/python.exe scripts/install_local_postgres.py
.venv/Scripts/python.exe scripts/local_postgres.py start
.venv/Scripts/python.exe -m aegis.cli setup-local
.venv/Scripts/python.exe -m aegis.cli seed
.venv/Scripts/uvicorn.exe aegis.api:app --host 127.0.0.1 --port 8000
~~~

Skip the copy command if .env already exists. Preserve your configuration. The native installer downloads the official PostgreSQL archive, verifies its published checksum and extracts only into ignored .local. PostgreSQL listens only on 127.0.0.1:55432. Generated local credentials stay in ignored .env.local. No Windows service or administrator installation is required.

In a second terminal:

~~~powershell
cd frontend
npm ci --ignore-scripts
npm run dev
~~~

Open http://127.0.0.1:5173. The backend is at http://127.0.0.1:8000, with /docs and /health/ready available. Local development admits the loopback owner only. Internet clients do not receive that bypass.

To stop the local database, stop the API first, then run:

~~~powershell
.venv/Scripts/python.exe scripts/local_postgres.py stop
~~~

Docker Compose is an alternative local database path once Docker/WSL are available. Set LOCAL_POSTGRES_PASSWORD in ignored .env before docker compose up -d db, then configure DATABASE_ADMIN_URL locally and run setup-local/seed. Do not run native and Docker databases on port 55432 together. Container files are provided but have not been built on this Windows host; do not treat their presence as a verified deployment.

## Try it

- Why has revenue declined over the past 90 days?
- Forecast sales in Saudi Arabia for the next 30 days.
- Which customers should we prioritize for retention?
- Why has revenue declined, forecast the next 30 days and identify inactive customers?

The mock planner supports a bounded vocabulary and default windows, and shows that label explicitly. It is not arbitrary autonomous text-to-SQL. SQL templates return actual database facts rather than hardcoded answers.

Set FAULT_INJECTION_ENABLED=true locally and restart the API to expose controlled fault selection. analytics_once retries only revenue; analytics_permanent exhausts its bounded budget. Optional research failure yields partial results only when independent mandatory work succeeds. Cancellation is cooperative after in-flight numerical work; hard subprocess interruption is not implemented.

## Verify

~~~powershell
.venv/Scripts/pytest.exe -q
.venv/Scripts/ruff.exe check backend tests scripts
.venv/Scripts/mypy.exe backend/src
.venv/Scripts/python.exe scripts/check_secrets.py
cd frontend
npm run build
npm run test:e2e
~~~

Browser tests require the API/frontend to be running. Windows tests use installed Edge; Linux uses Playwright Chromium. Database tests skip explicitly when no local database is configured. Local MLflow has a dependency deprecation warning from SQLAlchemy; results still execute and log. Inspect experiments with .venv/Scripts/mlflow.exe ui --backend-store-uri sqlite:///.local/mlflow/tracking.db.

Requirements locks include hashes and platform markers, resolved universally with uv 0.13.10. Install only requirements/core.lock for the runtime without optional local SHAP/MLflow/test tooling. No GPU or local LLM is required.

## Design and progress

| Document | Contents |
| --- | --- |
| [PLAN.md](./PLAN.md) | Verified progress, milestones and remaining work |
| [REQUIREMENTS.md](./REQUIREMENTS.md) | Scope and acceptance criteria |
| [ARCHITECTURE.md](./ARCHITECTURE.md) | Approved design; implementation may be incomplete |
| [DECISIONS.md](./DECISIONS.md) | Models, reasoning verification and compatibility decisions |
| [DATABASE_SCHEMA.md](./DATABASE_SCHEMA.md) | Target schema, metrics and data methodology |
| [EVALUATION_PLAN.md](./EVALUATION_PLAN.md) | Planned controlled evaluation |
| [SECURITY.md](./SECURITY.md) | Security design and verification requirements |

## Important outstanding work

NVIDIA analysis integration and reasoning controls, verified free OpenRouter mappings, Kimi escalation, Qdrant indexing/reranking, full synthetic scenario coverage, five-architecture benchmarks, per-user public quotas, hosted artifact storage, resource-isolated training and public deployment remain incomplete. Campaign events and external events tables currently have no generated records. Medium-profile capacity is untested. A checkpoint interruption/resume test passes; an operating-system process-kill recovery experiment is still outstanding.

Model performance is shown as measured, including weak results and baselines that win. No production availability or causal retention impact is claimed. Remote Supabase connection/modification and deployment retain separate user approval gates. Commit and push verified increments to dev; never commit secrets, merge into main or force-push.

## NVIDIA compatibility transport

The standalone [NVIDIA transport](./backend/src/aegis/nvidia.py) routes configured role models, validates JSON locally, bounds input/output/response sizes, and permits at most three attempts within a shared deadline. It accepts only the configured NVIDIA HTTPS integration endpoint, does not follow redirects, and does not implement OpenRouter fallback. Offline HTTP transport tests exercise these behaviors; authenticated NVIDIA access has not been verified.

[Provider usage](./backend/src/aegis/provider_usage.py) reserves every attempt in PostgreSQL before dispatch. One transaction lock enforces a shared requests/minute ceiling, calls/run, token reservations/run, global daily token reservations and a global OpenRouter daily ceiling for future adapters. Reservations survive new runtime instances. Failed calls and unknown consumption after interruption retain their reservations. Actual reported usage is recorded separately; larger actual counts are included in subsequent admission decisions. Input UTF-8 bytes plus framing allowance and output cap supply a conservative estimate, not a verified model tokenizer count. Admission-time capacity reserved for judging/reporting and per-user public quotas remain outstanding.

Defaults are 30 shared requests/minute, 20 attempts/run, 65,536 reserved tokens/run, 250,000 reserved tokens/day and 10 OpenRouter requests/day. These are project limits, not verified account allowances. The 60-second transport deadline includes retries/backoff; network reads also have timeouts. A long Retry-After ends the call instead of retrying early. No request bodies, upstream error bodies, credentials or private reasoning are written to the usage ledger.

After filling the existing blank NVIDIA configuration locally, a deliberately small probe can verify a configured role against the real service:

~~~powershell
.venv/Scripts/python.exe -m aegis.cli setup-local
.venv/Scripts/python.exe -m aegis.provider_probe --role classifier
~~~

The first command applies pending local schema migrations without reseeding or replacing credentials. The probe requires all configured role models, a local application/business database and available admission/usage budget. It sends only a fixed JSON compatibility question and records safe metadata under a separate probe owner. It scopes real-provider configuration to that command and leaves the console in its existing execution mode. `--role` selects another configured role; it never changes model assignment. Use the owner's free NVIDIA endpoint configuration; this does not verify billing/account allowances.

Probes explicitly use unverified provider-default reasoning. Requested off/low/high settings fail before dispatch until model-specific mappings have been verified. JSON success establishes basic response compatibility only; it does not establish native schema guarantees, reasoning control, autonomous SQL quality or end-to-end analysis. The API still rejects real-provider analyses and never substitutes mock planning.
