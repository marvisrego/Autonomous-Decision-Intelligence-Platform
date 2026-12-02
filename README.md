# AegisAI: Autonomous Decision Intelligence Platform

A working local analyst console for NovaMart, a fictional retailer operating in the UAE, Saudi Arabia and UK. Business data is synthetic; database queries, numerical analysis and model training are real.

**Two explicit modes are available:** deterministic mock execution for offline development, and verified NVIDIA role execution against Supabase and Qdrant. The configured cloud-data workflow ran successfully on 2026-12-02. Model training and the application still run locally. No architecture benchmark or public deployment is claimed.

![Actual local AegisAI console](./docs/screenshots/local-console.png)

## Working locally

- Versioned PostgreSQL schemas, isolated read-only/application/checkpoint roles and four transactional migrations, including private-table row-level security.
- Reproducible four-year small dataset: 1,000 customers, 200 products, 6,000 orders and 13,745 order items at seed 42. Related payments, returns, shipments, inventory, sessions and tickets reconcile.
- Revenue diagnostics with exact region/category decomposition, monthly charts and SQL lineage.
- Actual forecasting candidates, three chronological validation folds, separate held-out testing, baseline selection and residual-based uncertainty.
- Actual inactivity classifiers with point-in-time features, matured 90-day labels, purged temporal splits, calibration and retention ranking.
- Local MLflow experiments and SHAP explanations for supported selected classifiers.
- Parallel LangGraph workers, PostgreSQL checkpoints, selective retry, optional partial results and checkpoint resume.
- Real NVIDIA classification/planning, generated revenue SQL with independent contract reconciliation, bounded reporting and a semantic judge that cannot override hard checks.
- Canonical fictional knowledge in PostgreSQL; 2048-dimensional dense + BM25 hybrid Qdrant retrieval, RRF fusion, NVIDIA reranking and checksum-verified citations.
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
.venv/Scripts/pytest.exe -q --tb=no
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

Full synthetic scenario coverage, five-architecture benchmarks, per-user public quotas, hosted artifact storage, resource-isolated training and public deployment remain incomplete. Kimi and OpenRouter are disabled. Campaign events and external events tables currently have no generated records. Medium-profile capacity is untested. Local and real-provider checkpoint recovery passed. An actual OS process-kill test now verifies recovery after SQL acceptance and before judging, preserving the same artifact without another SQL task start. Killing in-flight numerical work and hard resource isolation remain unverified. The per-run call-count safeguard can still stop a run after tools finish; no aggregate token cap is enforced.

Model performance is shown as measured, including weak results and baselines that win. No production availability or causal retention impact is claimed. The owner explicitly authorized the configured Supabase/Qdrant uploads on 2026-12-02; other targets and deployment still require separate authorization. Commit and push verified increments to dev; never commit secrets, merge into main or force-push.

## NVIDIA compatibility transport

The [NVIDIA transport](./backend/src/aegis/nvidia.py) routes configured role models, validates JSON locally, bounds input/output/response sizes, and permits at most three attempts within a shared deadline. It accepts only the configured NVIDIA HTTPS integration endpoint and does not follow redirects. The [retrieval adapter](./backend/src/aegis/retrieval_provider.py) uses the separate embedding and model-specific reranking endpoints. All share the same durable usage ledger. Authenticated role execution, embeddings and reranking have passed against the owner's configured free endpoints; no paid fallback is implemented.

[Provider usage](./backend/src/aegis/provider_usage.py) records every attempt in PostgreSQL before dispatch. One transaction lock enforces a shared requests/minute ceiling, calls/run and a global OpenRouter daily ceiling for future adapters. Usage records survive new runtime instances, including failed calls and unknown consumption after interruption. Actual reported usage is recorded separately. Input UTF-8 bytes plus framing allowance and output cap supply a conservative estimate, not a verified model tokenizer count. These token counts are telemetry only: no aggregate per-run or daily token cap is enforced. Public per-user quotas remain outstanding.

Defaults are 30 shared requests/minute (below the owner's reported 40 RPM limit), 20 attempts/run and zero OpenRouter requests. Per-request input/output bounds protect context size and response completion; they are not NVIDIA daily token quotas. The 60-second transport deadline includes retries/backoff; network reads also have timeouts. A long Retry-After ends the call instead of retrying early. No request bodies, upstream error bodies, credentials or private reasoning are written to the usage ledger.

After filling the existing blank NVIDIA configuration locally, a deliberately small probe can verify a configured role against the real service:

~~~powershell
.venv/Scripts/python.exe -m aegis.cli setup-local
.venv/Scripts/python.exe -m aegis.provider_probe --role classifier
~~~

The first command applies pending local schema migrations without reseeding or replacing credentials. The probe requires all configured role models, a local application/business database and available admission/usage budget. It sends only a fixed JSON compatibility question and records safe metadata under a separate probe owner. It scopes real-provider configuration to that command and leaves the console in its existing execution mode. `--role` selects another configured role; it never changes model assignment. Use the owner's free NVIDIA endpoint configuration; this does not verify billing/account allowances.

Compatibility probes explicitly use unverified provider defaults. Real roles use tested, model-specific controls: thinking disabled for Bolt/Lightning, native low for Super planning/SQL and native high for its judge. Unknown model/effort combinations fail before dispatch. Bolt/Super requests use documented native JSON-schema guidance and local validation; Lightning uses local validation with bounded schema/citation corrections. Provider acceptance of a control does not measure its internal reasoning quality. Private reasoning is discarded. See [NVIDIA Super API controls](https://build.nvidia.com/nvidia/nemotron-3.5-super-vl-120b-a12b/apireference).

## Supabase and Qdrant workflow

The configured small dataset is uploaded to the owner's Supabase project, with 1,000 customers, 200 products and 6,000 orders plus related dimensions and transactions. Four fictional [knowledge documents](./knowledge/) resolve to eight chunks. PostgreSQL holds canonical versioned text; the existing Qdrant collection stores named dense/BM25 vectors and a versioned payload namespace. Existing collections are never recreated. New ingestion uses a namespace derived from the full corpus checksum, embedding model and dimensions, with separate vector point IDs and canonical chunk IDs. Re-ingestion of that namespace skips existing embeddings. Legacy cloud points remain readable; this continuation did not reindex them. In-memory Qdrant tests verify independent corpus/model versions, idempotence, model/namespace/point tamper rejection and canonical citation resolution.

Numerical report prose uses task-scoped evidence references that code resolves to exact values. Complete sentences copied from supplied limitations or cited canonical sources may retain their numerical definitions. Unsupported digit literals, invalid/null/cross-task references, duplicate task claims and known scoring-population misinterpretations are rejected. Rejected drafts are auditable artifacts excluded from accepted-task lookup. Research claims require substantive cited source text, and the model judge receives the original question with an explicit coverage verdict. The forecast reporting context includes a computed point total and date window; daily empirical interval bounds are not summed into a horizon-total interval. These checks do not prove semantic correctness: number words, units, interpretation and requested coverage still need model/content review.

A question-aware semantic rejection can trigger one bounded report correction without rerunning accepted tools. The allowance is consumed durably before dispatch, including failures and interruption; rejected verdicts remain auditable. Local validation and [Ubuntu CI](https://github.com/marvisrego/Autonomous-Decision-Intelligence-Platform/actions/runs/46873823217) pass 160 backend tests and five browser regressions. After a reporting revalidation with explicitly reused evidence, a fresh browser-submitted four-tool workflow also passed model and content review: each tool started once with no accepted-task or draft reuse. Exact case IDs and retained failures are in [HANDOFF.md](./HANDOFF.md). Broader report evaluation remains separate follow-up work.

Remote administrative commands require the explicitly approved project reference and verify it against both HTTPS and database configuration. They are separate from the local-only CLI:

~~~powershell
.venv/Scripts/python.exe -m aegis.cloud_admin --target YOUR_APPROVED_PROJECT_REF
.venv/Scripts/python.exe -m aegis.knowledge_admin --target YOUR_APPROVED_PROJECT_REF
~~~

The cloud command writes three restricted runtime URLs into ignored .env.cloud and retains local .env.local. Existing data with an incompatible checksum/count or an unrelated schema/role collision stops the upload. It does not overwrite datasets or rotate existing credentials. Managed migrations change Aegis schemas/roles, not database-wide PUBLIC built-in-function or temporary-table permissions. SQL AST restrictions, read-only transactions and bounded extraction remain enforced for generated queries.

Use the cloud profile after the owner-authorized setup:

~~~powershell
$env:AEGIS_RUNTIME_PROFILE='cloud'
.venv/Scripts/uvicorn.exe aegis.api:app --host 127.0.0.1 --port 8000
~~~

The configured .env.cloud now selects real_provider; the blank example/default local setup stays mock. Run the usual frontend on port 5173. Live execution requires the tester allowlist, including resume; the development bypass applies only to actual loopback connections. Anonymous/authenticated Supabase client roles cannot read private business/application/knowledge schemas. Actual hosted user login and public per-user admission remain unverified.

Verified examples: a combined revenue/30-day forecast/customer/research run completed all tools and recovered a judge checkpoint without repeating accepted work. Its model judge returned PASS, but manual review caught an unsupported interpretation of the 400-customer scoring population as observed inactivity. That briefing is now withheld and the run is marked for review; the original draft, judge verdict and accepted tools remain auditable. Reporter context now explicitly distinguishes scoring population from inactive counts, and a hard check rejects the observed error class. This targeted check is not a complete formal verifier of prose; semantic judging remains fallible. A fresh browser-submitted revenue-definition question passed end to end and content review. Initial reporting-size, citation and judge-output failures remain in history. Budget exhaustion stopped an earlier run without expanding the budget. These are integration checks, not a five-architecture evaluation.

![Actual cloud-backed knowledge analysis](./docs/screenshots/cloud-knowledge-analysis.png)

![Actual four-tool graph; final briefing withheld after population review](./docs/screenshots/cloud-workflow-graph.png)
