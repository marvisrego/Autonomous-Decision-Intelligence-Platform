# AegisAI session handoff

Updated: 2026-12-02, Asia/Dubai. Read this before continuing in a new session.

## Continuation correction: provider limits and pending reporting changes

The owner explicitly clarified that NVIDIA has a 40 RPM limit, with no aggregate token allowance. Removed the app-imposed daily and per-run token caps from runtime settings, dispatch checks and the example configuration. Token estimates, actual usage and uncertain-call records remain telemetry; historical cap/headroom instructions below are superseded. Keep the shared 30 RPM ceiling below the reported 40 RPM, bounded retries, call-count safeguards and per-request context/output bounds. Do not block live verification based on the former 250,000/day or 65,536/run token caps. Existing ignored environment entries for those removed settings have no runtime effect.

The owner authorized engineering continuation. This section supersedes the older documentation-only entry point and historical next-step/cap instructions below. The platform remains in development.

Implemented this continuation:

- Numerical report references resolve exact task-scoped facts. Unbound digit literals, malformed/null/cross-task references and duplicate claims fail. Exact complete sentences copied from supplied limitations or cited source text may retain numeric definitions. The scoring-population guard checks claims from all tasks and limitations. Research claims require substantive cited source text. These are bounded checks, not a proof of semantic correctness; number words, units, interpretation and question coverage still require model/content review.
- Forecast reporting includes a deterministic point total and window; daily interval bounds are not added into a horizon-total interval. Revenue reporting includes computed country contributions. Semantic review receives the original question and a question_addressed verdict. One semantic report correction is allowed, persisted across draft reuse; both rejected hard-check drafts and semantic verdicts are auditable and excluded from accepted-task lookup.
- New ingestion uses full corpus/model/dimension namespaces and separate Qdrant point/canonical chunk IDs. Legacy indexes remain readable. In-memory tests cover idempotence, changed corpus/model versions, canonical resolution and tampered metadata/point IDs. No cloud reindex, reseed, new migration or collection replacement occurred.
- An actual OS process-kill test passes after accepted SQL and before judging. A fresh process context resumes the PostgreSQL checkpoint with the same artifact and exactly one SQL task start. This uses mock orchestration with real local SQL/checkpoints; in-flight numerical termination and real-provider process-kill recovery remain unverified.

Latest local validation: **160 backend tests passed**, including actual local PostgreSQL, process-kill recovery and correction-dispatch failure/resume. **Five Edge Playwright regressions passed** (mock/local orchestration and a provider-history fixture, separate from live validation). Ruff lint/format, mypy, dependency checks, source secret checks, frontend type/build and formatting checks passed. The reviewed live briefing renders in browser history and its HTML export returned HTTP 200 with the verified forecast and scoring definition. Existing MLflow SQLAlchemy and frontend bundler warnings remain. Browser inspection also showed duplicate Supabase-client warnings; actual hosted login remains pending.

Live evaluation cases from this continuation:

- `3c8d1937-0ff3-4f2a-a001-a7c62a7d6d82`: all four tools accepted; reporting repairs/resumes preserved them. A question-aware model judge correctly rejected omission of the forecast value. Remains failed.
- `b8d097bd-f47c-4eb7-9a66-9384a61fea19`: all tools accepted and model judge PASS, but manual review found a generic research claim that cited guides without explaining requested definitions. Briefing withheld; failed / REPORT_QUESTION_REVIEW_REQUIRED, append-only report_review_failed event, original draft/verdict preserved. Do not cite its former PASS as a successful complete briefing.
- `8581b42c-87fb-4197-ae7d-3796d062adea`: fresh real classification/planning, SQL, training, hybrid retrieval; four tools accepted. Semantic review rejected missing research/country coverage. Remains failed with its verdict retained.
- `fd0c45b0-e8ff-4cf9-902b-c4ffd12d75bb`: **completed reporting revalidation with model PASS / question_addressed=true and subsequent content review**. It explicitly imported the accepted outputs from the previous run for the identical question, dataset, country scope and horizon; accepted_evidence_imported events record original artifact IDs. Four tools were reused, with no new numerical training, classification/planning or retrieval claimed for this evaluation. The final briefing includes country contributions, AED 24,800.4224925 forecast over 2026-01-01..2026-01-30, WAPE 0.66865047143069, 400 customers eligible for scoring with unknown current inactivity, ROC AUC 0.5285714285714286, and canonical revenue/inactivity definitions. This demonstrates the repaired report on reused evidence, not an architecture benchmark or general hallucination guarantee. The semantic correction loop is regression-tested; this final live evaluation passed without needing that loop.
- `c4f3d597-aed3-4527-9212-416e6ca7889a`: **fresh browser-submitted complete real-provider workflow passed**, followed by content review recorded in report_content_reviewed. Revenue, forecast, customers and research each started exactly once; no task_reused, accepted_evidence_imported or report_draft_reused events occurred. Classifier, planner, SQL, reporting and judge each completed one real role call; retrieval used the live existing cloud index. The final report includes the same measured country contributions, forecast total/window/error, correct scoring-population distinction, and canonical revenue/inactivity definitions. Model verdict PASS / question_addressed=true; hard contracts were independently rechecked against the stored draft/artifacts. This establishes this fresh integration case, not broad semantic reliability or a benchmark.

Implementation commit **ec4487f7bcde7f28939b9d695ef8a3724d334bb3**, pushed to dev, passed [Ubuntu CI 46873823217](https://github.com/marvisrego/Autonomous-Decision-Intelligence-Platform/actions/runs/46873823217): 160 backend tests and five browser tests, plus lint/type/build checks. Any subsequent commit recording this fresh-run evidence is documentation only.

Local API was restarted with AEGIS_RUNTIME_PROFILE=cloud and frontend on 5173; PostgreSQL remains on 55432. Recheck processes after a session change. ARTIFACT_ROOT remains artifacts. No deployment was performed.

The fresh end-to-end verification is now complete for the case above. Next: broaden question/retrieval/outage evaluation, complete customer-disjoint/leakage/calibration and scenario evaluations, five-architecture/matched-model benchmarks, resource isolation, hosted authentication/admission and durable artifact requirements. Preserve all failed cases and truthful weak metrics. Deployment remains separately authorized. Follow the established dev-only commit/push workflow, without force-pushing or merging main.

## New-session entry point: current status and resume facts

This section is authoritative over the chronological notes below. **The full platform is not finished.** The user explicitly challenged that distinction and was told the uploads/integration are complete, while combined reporting correctness, broader evaluation, production safeguards and deployment are unfinished. Do not describe the project as complete, production-ready or publicly deployed.

The latest request was to provide comprehensive, factual resume bullets about the project/architecture/LangGraph and update this handoff for a new session. This documentation task does not ask for more implementation, provider experiments, uploads or deployment. The working tree was clean at the start. The latest implementation commit is **51320c2, Connect Supabase and Qdrant to bounded NVIDIA workflows**, pushed to dev. [Its CI run](https://github.com/marvisrego/Autonomous-Decision-Intelligence-Platform/actions/runs/46834080719) was checked again and succeeded: **120 backend tests and five Playwright browser tests**, plus lint/type/build checks. Any later handoff-only commit is documentation, not a new implementation milestone.

Fresh local process check during this update: **only PostgreSQL port 55432 is listening; API 8000 and frontend 5173 are stopped.** Do not claim the console is currently live. No provider calls or remote writes were made for the resume/documentation task. Do not restart servers unless needed for a later authorized task.

### Implemented architecture: safe resume/interview claims

- AegisAI is an in-development decision-intelligence portfolio platform for NovaMart, a fictional retailer across UAE, Saudi Arabia and UK. Business data is synthetic; SQL execution, model training, backtests, embeddings, reranking and recorded provider calls are real.
- Actual LangGraph graph nodes are **schedule, worker and judge**, built with StateGraph and typed state. Conditional dispatch uses Send for ready-task fan-out, with max_concurrency=3. Classification/planning run before the graph; reporting and semantic review execute within the graph's judge stage. Do not claim every model role is a separate graph node or autonomous process.
- Pydantic plan contracts include capability, dependencies, mandatory status and acceptance rules. DAG validation rejects duplicate IDs, missing dependencies and cycles. Reducers merge independent results while rejecting conflicting replacements of accepted outputs.
- Execution uses real NVIDIA role calls for classification, planning, SQL generation, reporting and semantic review. Bolt E4B handles classification; Super VL handles planning/SQL/judging; Lightning handles reporting. Numerical/ML tools are bounded Python functions, not model-invented calculations or generated Python execution. Embedding/reranking have separate NVIDIA adapters.
- Supabase PostgreSQL stores the business dataset, application runs/events, canonical knowledge and checkpoints in separate schemas. Restricted reader/application/checkpoint roles and four transactional migrations are implemented. Private-table RLS and denial of anon/authenticated client-schema access were checked on the configured project. Owner checks are also enforced in the API; do not imply SQL RLS itself implements per-user application ownership.
- Versioned seed-42 data covers four years through 2025-12-31: 1,000 customers, 200 products, 6,000 orders and 13,745 items, plus payments, refunds, inventory, sessions and support data. Re-upload verifies the checksum and actual table counts without replacing records. This is a small synthetic workload, not a production-scale deployment.
- Generated revenue SELECTs pass a SQLGlot AST/table/function allowlist, read-only execution, row/time limits and exact reconciliation against an independent fixed country/category/period metric query. Scope is bounded revenue diagnostics, not unrestricted natural-language-to-SQL.
- Revenue diagnostics reconcile AED-normalized sales/refunds by country/category and expose SQL lineage. Accounting contributions identify where a change occurred, not causal effects.
- Forecasting supports 30/60/90 days using naive, seasonal-naive, exponential-smoothing and Random Forest candidates. Three chronological validation folds select a method; a separate held-out period evaluates it. Earlier residuals supply empirical prediction intervals. Do not invent forecasting uplift; baselines can win and measured errors can be weak.
- Customer tools construct RFM/point-in-time features with 180-day observations, matured 90-day inactivity labels and purged temporal cohorts. Prevalence, Logistic Regression and Random Forest candidates, probability calibration, measured held-out metrics, sampled SHAP and local MLflow tracking are implemented. Risk-times-historical-value ranking is a heuristic, not causal uplift or customer lifetime value. Customer-disjoint evaluation remains pending.
- Hybrid RAG uses NVIDIA 2048-dimensional embeddings plus deterministic hashed BM25 sparse features, Qdrant server-side IDF, reciprocal rank fusion and NVIDIA reranking. Four fictional source documents/eight chunks are indexed. Canonical text is resolved from PostgreSQL and checksum validated; no fuzzy search or large-corpus retrieval benchmark is claimed.
- PostgreSQL checkpoints, accepted artifact reuse, bounded retries/corrections, optional partial results, cooperative cancellation, report-draft caching and durable SSE replay are implemented. Real checkpoint recovery reused accepted tools/drafts. OS process-kill recovery and hard numerical-task termination have not been verified.
- All chat, embedding, reranking and retry calls share a durable 30 RPM reservation ceiling below the owner's reported 40 RPM. Run/daily call/token limits and unknown-usage accounting persist in PostgreSQL. This is quota control, not a measured cost reduction or latency improvement. OpenRouter and Kimi are disabled.
- React/TypeScript/Vite/Tailwind frontend includes React Flow execution visualization, Recharts, history, themes, mobile/keyboard controls, source citations, evidence inspection and HTML/CSV/JSON downloads. Late responses from an old stream cannot overwrite the selected run; a browser regression test covers that race.
- Application/ML compute remains local, with cloud-backed Supabase/Qdrant data and hosted NVIDIA inference. Artifacts and MLflow remain local. Render deployment, durable hosted artifacts and production user admission are pending. Supabase Auth integration exists, but real hosted-user login has not been verified.

### Reporting correctness: do not omit this from continuation context

The combined run's four numerical/retrieval tasks were accepted and checkpoint recovery worked, but its model judge falsely accepted a claim that all 400 customers eligible for scoring were inactive. Manual review withheld the briefing and changed the run to failed / REPORT_POPULATION_REVIEW_REQUIRED. Original tool artifacts, report draft and model verdict remain auditable. A targeted population guard and explicit scoring-population definitions were added and unit-tested; a new live combined run has **not** verified the revised guard. A fresh knowledge-only browser question passed with supported canonical-source claims. Do not call the combined final report correct, claim hallucination-free reporting, or describe the targeted wording guard as a general semantic proof system.

### Next engineering priorities when implementation is requested

1. Strengthen fact-bound reporting: separate scored populations, predictions and observed labels; validate numerical references and requested-question coverage before publishing. Expand negative tests beyond the observed wording pattern. Preserve model-review failures as evaluation cases.
2. Check current UTC-day provider ledger/headroom before live tests. The 235,623 reserved / 57,614 reported token snapshot below is historical for 2026-12-02, not a timeless current balance. Do not silently raise caps or refund failed/unknown calls. Add admission-time judge/report headroom.
3. Revalidate a new combined workflow with the revised reporting contracts when budget allows, without re-uploading the existing dataset or clearing history.
4. Implement namespace-aware Qdrant point IDs before changed-corpus/model reindexing; current collision checks stop safely. Add broader retrieval relevance/outage checks.
5. Complete the remaining synthetic scenarios, customer-disjoint/leakage/calibration evaluation, controlled process interruption, resource isolation and five-architecture/matched-model benchmarks. Do not list XGBoost, SARIMA or benchmark improvements as implemented merely because packages/plans exist.
6. Complete real user-login/public admission and hosted artifact requirements, then measure free-tier fit. Deployment still requires separate approval. Existing remote-upload authorization covers only the configured project/collection.

For resume use, choose 4-6 strong bullets from the implemented facts; retain "in development" and synthetic-data context. The strongest substantiated quantitative claims are dataset scale, supported horizons, 2048 embedding dimensions, three validation folds, 30 RPM shared quota, 120 backend tests and five browser tests. There is no measured business impact, architecture speedup, retrieval-accuracy uplift, cost saving or finished production deployment to cite.

## Latest authorized cloud uploads and working real workflow

The user explicitly authorized embeddings/Qdrant ingestion, uploading the configured Supabase data and checking the workflow, while preserving the 40 RPM account limit. This supersedes historical "no remote writes"/"mock-only" statements below **for the configured targets only**. Public deployment is still unauthorized.

Supabase target: `uszutswtqmnebbnbzzst`, using the configured session pooler on port 5432. Preflight found no Aegis schemas or roles. Four migrations, isolated reader/app/checkpoint logins and the seed-42 small dataset were uploaded; dataset UUID/checksum remain those below. A rerun returned already_loaded=true and verified every table count. The database measured about 30 MB during validation. Private business/app/knowledge tables have RLS, and anon/authenticated client roles lack schema access. Actual cloud reader writes/private-app reads and app knowledge writes were denied. Managed setup deliberately avoids changing database-wide PUBLIC privileges; the reader's direct pg_sleep/TEMP denial tests apply to the local instance, while runtime SQL AST restrictions apply to both.

Qdrant: existing `AgenticCollection`, eight points under `aegis-knowledge-7b882309a1f42c2c`. Each has named dense (2048/Cosine) and BM25 sparse vectors with server-side IDF. Canonical text is four fictional documents/eight chunks in Supabase knowledge tables; sources are only [knowledge/](./knowledge/). Hidden evaluator fixtures were not read by ingestion or uploaded. A second ingestion reported new_embeddings=0. No collection was recreated or unrelated points overwritten. Dense + hashed lexical BM25 prefetches use RRF, followed by actual NVIDIA reranking; citations are resolved from PostgreSQL and checksum checked. Fuzzy matching is not claimed.

New modules: [cloud_admin.py](./backend/src/aegis/cloud_admin.py), [knowledge_admin.py](./backend/src/aegis/knowledge_admin.py), [knowledge.py](./backend/src/aegis/knowledge.py), [retrieval_provider.py](./backend/src/aegis/retrieval_provider.py), [real_roles.py](./backend/src/aegis/real_roles.py). Local administration remains local-only; named-target remote administration is separate. The ignored .env.cloud holds generated runtime credentials and EXECUTION_MODE=real_provider. **Keep ARTIFACT_ROOT=artifacts for existing runs**; changing it would invalidate stored relative artifact references. .env.local remains the local database profile. Never print either file. API startup uses AEGIS_RUNTIME_PROFILE=cloud; get_settings loads .env + the selected profile. Settings() directly still defaults to the local profile, so use Settings.from_profile('cloud') for cloud tooling.

Native off controls for Bolt/Lightning and low/high controls for Super were exercised with real calls. Super/Bolt also use native schema guidance plus Pydantic validation; Lightning's API does not document that guidance and uses bounded local validation/correction. Actual graph flow is classifier -> planner -> dependency-scheduled tools (LLM-generated, independently reconciled revenue SQL; real forecasting/customer training; live hybrid RAG) -> reporting -> hard-constrained semantic judge. Reports/citations must reference actual accepted tasks and full canonical chunk IDs. Cached report drafts are reusable, not published until the judge passes. Non-tester live execution/resume is denied. Same-model OpenRouter fallback and Kimi remain disabled.

Verified real runs: `1c7a33fa-b51d-4d65-8292-3eadcba90631` completed all four capabilities with judge PASS. It initially hit a truncated high-judge response; checkpoint resume reused its report draft and every tool task started exactly once. Its eight reservations totalled 63,488 estimated tokens and reported 14,996 actual tokens; the hard 65,536 limit was retained. Earlier run `969d2581-5fd1-4536-b530-101141dbda30` exhausted its budget after reporting repairs; it remains failed. Browser run `de754e31-8476-4c7b-b26d-eeb9698b2c0e` resumed after a reporting citation-contract fix and passed. Fresh browser run `96aab365-6551-4675-91e9-f47a2ed0f259` passed research/reporting/judging from initial POST through completion, with zero browser runtime errors. Initial unsupported classification/citation failures remain in history; they were not relabelled as successes.

**Subsequent manual content audit changed the combined run's final disposition:** its narrative falsely called all 400 customers eligible for scoring inactive. `eligible_customers` is the current scoring population (`label=False`), not observed inactivity. The model judge had falsely accepted that sentence. An append-only report_review_failed event records the finding; current status is failed / REPORT_POPULATION_REVIEW_REQUIRED and the final report is withheld. The four accepted tool artifacts, original draft and original judge verdict were preserved. Result.review records FAIL separately from the historical model PASS. Reporter context now names current_scoring_population and unknown observed_current_inactive_count; a tested hard guard rejects that observed prose error class, with one bounded correction. It is not a complete semantic verifier. The revised combined reporting guard is offline-tested, not revalidated with another live combined run; the project's daily reservation cap was retained. The fresh knowledge-only run passed content review. Do not cite the old model PASS as proof of a correct combined briefing.

The browser review also found and fixed late old-stream responses overwriting a newly selected run. All run-detail requests now share the effect's abort signal, and historical graph states use accepted artifacts immediately. Tests cover the stale-response race. Actual screenshots are [cloud-knowledge-analysis.png](./docs/screenshots/cloud-knowledge-analysis.png) and [cloud-workflow-graph.png](./docs/screenshots/cloud-workflow-graph.png).

Final validation: **120 backend tests passed** with the actual local PostgreSQL, including generated-query contract comparison, role/resume authorization, citation integrity, sparse/hybrid retrieval, draft reuse, population interpretation and export escaping. Ruff lint/format, mypy, pip dependency checks and source secret checks passed. Frontend build passed; four browser regressions passed before the last UI race fix, and the two relevant UI tests passed afterward (CI now runs five browser tests). A read-only live UI recheck confirmed correct history selection, four accepted graph nodes and expanded canonical citations without further NVIDIA calls. Shared NVIDIA ceiling remains 30 RPM across chat/embedding/rerank/retries, below the owner's 40. Final observed peak: **five reservations per rolling minute**. Final ledger for this UTC day: 235,623 conservative reserved tokens and 57,614 reported tokens; unknown usage is not refunded. Only 14,377 of the project's 250,000 daily reservation cap remains today, so do not run more provider experiments or silently expand the cap. The cap is a project limit, not a verified NVIDIA account allowance. Automatic judge/report headroom is still pending. No real user-login, deployment, process-kill experiment or architecture benchmark is claimed.

Final API readiness returned real_provider/cloud. The fresh knowledge HTML export includes its validated briefing, and its stored artifact resolves with the existing artifact root. Current Supabase database size was 30,135,987 bytes. Changing corpus content or embedding models still needs a tested namespace-aware reindex path: shared chunk point IDs currently stop safely on a namespace/model collision instead of overwriting. Do not delete/recreate the collection as a workaround.

The local API and Vite were started on 8000/5173 against the cloud profile. Check ports in a later session. The original local dataset and credentials remain intact. Continue with CI verification for the latest dev commit, public admission/resource isolation, knowledge outage tests, customer/forecast evaluation gaps and the five-architecture framework; do not redo ingestion or reset datasets.

## Latest configuration and live checks (supersedes provider/configuration claims below)

On 2026-12-02 the owner populated NVIDIA, Qdrant and Supabase configuration and requested connection checks and removal of OpenRouter fallback. Environment files now expose one NVIDIA key and separate full `NVIDIA_CHAT_URL`, `NVIDIA_EMBEDDING_URL` and `NVIDIA_RERANKING_URL`. OpenRouter settings were removed and its default call allowance is zero. Retain the three runtime database URLs: the read-only business reader, app-state writer and checkpoint writer have separate permissions. Existing `.env.local` database URLs still override `.env` and point to the working local instance; they were tested successfully and were not switched to cloud.

Authenticated direct NVIDIA smoke calls passed for Bolt E4B, Super VL, Lightning, Embed 1B (actual output: 2048 dimensions) and Rerank 8B (relevant passage ranked first). Bolt and embedding requests initially had transient read errors and passed one retry. Chat probes requested thinking disabled and validated a minimal JSON reply; low/high reasoning, grounding, full analyses and sustained latency remain unverified. Super VL returned `private/nvidia/nemotron-3.5-super-120b-a12b`; the chat transport now accepts that exact response alias only for the configured Super VL model.

Qdrant `AgenticCollection` is green and empty, with named `dense` (2048, Cosine) and `bm25` (IDF enabled). The owner chose hybrid search for future expansion. Sparse indexing, hybrid fusion and retrieval adapters still need implementation; collection configuration alone does not activate hybrid or fuzzy matching.

The owner's PostgreSQL URI was mistakenly in `SUPABASE_URL`; it was moved to `DATABASE_ADMIN_URL`, URI password delimiters were encoded, TLS was required and the HTTPS project URL was derived from the database project reference. A remote PostgreSQL connection passed explicit `SET TRANSACTION READ ONLY` and `SELECT` checks; none of the project schemas (`business`, `app`, `checkpoints`) exist there. No cloud migrations, roles, inserts or vector uploads were performed. The owner replaced the mistaken publishable-key value and a fresh check passed: Auth settings returned HTTP 200. The REST OpenAPI root requires a secret API key and returns 401 for a publishable key; this is not a credential failure. A read-only request to an intentionally nonexistent REST table returned HTTP 404 / PGRST205, confirming the publishable key is accepted by PostgREST. No secret API key is required for the configured public client. Real user login/JWT verification and application-table permissions remain untested. Execution remains `mock`; passing provider smoke checks does not enable real analysis mode.

Validation after these changes: 61 transport/config/security tests passed, Ruff checks passed and mypy passed for the changed source modules. Credentials were kept in ignored local environment files.

## Latest continuation (supersedes historical paused-state notes below)

The user explicitly requested continuation on 2026-12-02. Implementation has resumed. The four inherited changes described below were reviewed and pushed to dev as **1c6379c, Fix optional fault execution and checkpoint controls**. All 36 backend tests and three browser tests passed; frontend build/formatting, Ruff and mypy passed. An initial browser run overlapped the database tests and hit the shared run admission limit; running browser tests separately passed all three. Keep database suites and browser execution sequential on this shared local instance.

The next increment adds [nvidia.py](./backend/src/aegis/nvidia.py), [provider_usage.py](./backend/src/aegis/provider_usage.py) and [provider_probe.py](./backend/src/aegis/provider_probe.py). Migration 3 adds role/model/reserved-token metadata and usage indexes. It has been applied to the existing local database with setup-local; data and credentials were preserved. The transport routes role models, bounds calls and responses, validates structured output locally and records each attempt before dispatch through a PostgreSQL transaction lock. Shared RPM, per-run calls/token estimates, global daily token estimates and the future OpenRouter daily cap are implemented. Unknown/failed consumption retains reservations. Admission-time judge/reporting headroom is still pending. New settings and the local probe command are documented in [README.md](./README.md).

Final local verification for that increment: **81 backend tests passed**, including real PostgreSQL reservation concurrency and 45 new transport/probe/usage tests; Ruff lint/format, mypy, pip dependency checks and source secret checks passed. Running setup-local again succeeded, confirming migration rerun behavior. The earlier frontend build and three browser tests passed in this continuation; frontend code is unchanged by the provider increment. The existing upstream MLflow/SQLAlchemy warning remains. [CI for 1c6379c](https://github.com/marvisrego/Autonomous-Decision-Intelligence-Platform/actions/runs/46818781824) succeeded on Ubuntu. Check the latest dev commit's CI separately after pushing the provider increment; this result applies to the preceding fixes only.

**Live provider work remains blocked by blank configuration.** A presence-only check during this continuation found NVIDIA_API_KEY, NVIDIA_BASE_URL and all five role-model settings still blank. No NVIDIA/OpenRouter call was made. The user was asked asynchronously to fill settings locally; no answer had arrived when this note was written. Do not print values. Once configured, the bounded probe can test basic JSON compatibility with provider-default reasoning. It does not enable real analyses or establish off/low/high controls. The API deliberately remains mock-only, and requested reasoning settings fail rather than being silently mapped. OpenRouter and Kimi remain disabled.

The local PostgreSQL, API (127.0.0.1:8000, ephemeral FAULT_INJECTION_ENABLED=true) and Vite (127.0.0.1:5173) were started during this continuation. Check process/port state in a later session instead of assuming they persist. Remote Supabase and deployment gates remain unchanged. The historical handoff below provides product context and earlier evidence; the four-change pending-diff instructions no longer apply.

## Immediate state and user intent

The user paused implementation to conserve their usage limit, then requested this comprehensive handoff so they would not need to repeat context. **Implementation remains paused.** This handoff request does not authorize resuming implementation now. When the user asks to continue, pick up from the existing code and pending diff; do not restart discovery or rebuild the project.

The user originally said to connect this workspace to their GitHub repository and keep committing to dev as changes are made. The initial requirements interview and architecture review are complete. On 2026-12-01 the user approved the plan with “sounds good go ahead”. Routine local implementation and ongoing dev commits/pushes are authorized. Remote Supabase connection/modification and deployment retain separate approval gates.

## Workspace and Git

- Workspace: C:/Users/marvi/PROJECTS/Autonomous Decision Intelligence Platform
- Shell: Windows PowerShell; use forward slashes in Markdown links and quote paths containing spaces.
- Remote: https://github.com/marvisrego/Autonomous-Decision-Intelligence-Platform.git
- Current branch: dev, tracking origin/dev.
- Do not force-push or merge into main. Preserve user changes and existing credentials.
- Commit style: short imperative subjects. Apply the available commit skill when committing.

Pushed commits before this handoff:

| Commit | Change |
| --- | --- |
| 26448db | Document AegisAI requirements and proposed architecture |
| 06b339e | Implement local PostgreSQL analytics console and recovery |
| 09c7a3a | Add Linux PostgreSQL CI and document the local console |

This handoff is being committed separately after 09c7a3a. Check git log for its hash. Only this file should be included in that commit; the four code changes below must remain intact and uncommitted.

## Four pending code changes: preserve and review first

These were already tested locally before the pause, but were not committed or pushed:

1. [backend/src/aegis/api.py](./backend/src/aegis/api.py): selecting the optional_research fault adds an explicit optional research task even when the question only asks about revenue. This makes the fault selector actually trigger the intended failure path.
2. [frontend/src/App.tsx](./frontend/src/App.tsx): a streamEpoch restarts the event watcher when selecting the same historical run; task_reused renders as accepted; interrupted runs expose a Resume checkpoint button calling the existing endpoint.
3. [frontend/e2e/console.spec.ts](./frontend/e2e/console.spec.ts): adds a combined analysis browser test asserting real forecasting and customer results appear.
4. [tests/test_resume_api.py](./tests/test_resume_api.py): adds a test that optional fault injection requires tester permission, creates the optional task and produces a partial report with INJECTED_OPTIONAL_RESEARCH.

Last diff: four files, 90 insertions and four deletions. Review git diff rather than assuming the worktree matches a clean checkout. Do not discard/reset this work. Commit it as a coherent verified increment when implementation resumes.

## Product and agreed scope

Project name: **AegisAI, Autonomous Decision Intelligence Platform**. It is a flagship technical portfolio project demonstrating real data engineering, statistics, classical ML, agent orchestration, evaluation and recovery, not a generic chatbot or a prompt-only multi-agent demo.

Fictional company: **NovaMart**, a multinational online retailer operating in the UAE, Saudi Arabia and UK. All business data/identities are synthetic. Primary user: business analyst, with technical reviewers able to inspect SQL, lineage, models, validation and execution traces.

Three agreed capabilities, delivered in this order:

1. Revenue diagnostics, including country/category contributions and evidence.
2. Sales/demand forecasting for 30, 60 and 90 days, actual candidates and baselines, chronological backtests and uncertainty.
3. Customer intelligence: RFM, inactivity prediction and retention prioritization. Accepted initial inactivity definition: no completed purchase in the following 90 days, with a proposed 180-day observation window and matured labels.

Users can ask free-text questions within supported capabilities; clarify unsupported/ambiguous requests. Dataset uploads are deferred. Downloadable HTML/CSV/JSON reports are the first agreed implementation; PDF/DOCX export is not implemented.

Frontend: React/TypeScript, dark/light themes, live execution graph, inspectable SQL/model evidence, history, real fault controls and evaluation dashboard. Public visitors eventually view reviewed examples; launching costly analyses requires authentication. Faults additionally require tester entitlement.

**Strictly free tiers.** No paid models, paid instances or billable provisioning. Render is the intended public deployment target, subject to actual memory/CPU fit tests. Larger workloads can remain local, clearly labelled. Never silently substitute precomputed models for newly trained models.

## Approved technology direction

- Python 3.12, LangGraph, Pydantic, FastAPI and SSE.
- Supabase PostgreSQL as the primary business database and query engine. User explicitly chose “supabase postgres” after a DuckDB proposal; DuckDB is deferred. Parquet can be an artifact format.
- Separate business, application, knowledge and checkpoint responsibilities/permissions.
- User has Supabase and Qdrant accounts. Project identity, cluster details and access are not configured or verified.
- Qdrant for internal fictional documents, with canonical source text in PostgreSQL. External web research is deferred.
- NVIDIA primary inference; OpenRouter same-model fallback only where availability, free routing and compatibility are verified.
- MLflow local experiment tracking; optional LangSmith disabled by default.
- React, Vite, Tailwind, React Flow and Recharts.
- Five benchmark variants: single agent, sequential specialists, parallel specialists, parallel + judge, parallel + judge + recovery. Add matched-model ablations to avoid attributing model differences to orchestration alone.

## User-selected model allocation

| Role | Model | Requested reasoning |
| --- | --- | --- |
| Query classification | Bolt E4B | Off |
| Planner | Nemotron 3.5 Super VL | Low |
| SQL agent | Nemotron 3.5 Super VL | Low |
| Analytics / ML / forecasting / research | Nemotron 3.5 Lightning | Off |
| Judge | Nemotron 3.5 Super VL | High |
| Reporting | Nemotron 3.5 Lightning | Off |
| Complex semantic escalation | Kimi K3.1 Pro | Task-dependent |
| Embedding | Nemotron 3.5 Embed 1B | N/A |
| Reranking | Nemotron 3.5 Rerank 8B | N/A |

Catalog IDs found during research:

- nvidia/nemotron-3.5-bolt-e4b
- nvidia/nemotron-3.5-super-vl-120b-a12b
- nvidia/nemotron-3.5-lightning-30b-a3b
- nvidia/nemotron-3.5-embed-1b
- nvidia/nemotron-3.5-rerank-8b

NVIDIA examples showed enable_thinking and Lightning reasoning_budget; universal native Low/High controls were not confirmed. Do not silently map unsupported reasoning_effort values or claim the requested effort was applied. Kimi self-hosted support was found, but a free hosted NVIDIA/OpenRouter route was not verified. Reranking has a separate model-specific retrieval endpoint, not a generic chat endpoint. Verify embedding dimension before creating a new namespaced collection; never overwrite the user's existing collection.

User-reported NVIDIA quota: 40 RPM. Proposed shared ceiling: 30/min, counting all roles/retries. User initially guessed OpenRouter 20/day; official free-model documentation then stated 20 RPM and 50/day, with account-dependent allowances. Proposed project fallback cap: 10/day globally. Refresh current account/provider facts before use; no authenticated quota checks have run.

## Implemented and verified local behavior

- Workspace-local PostgreSQL 17.12 binary installation, checksum verified from EDB; no administrator installation or Windows service changes.
- Two transactional schema migrations and restricted reader/app/checkpoint logins. Administrator initializes checkpoint tables; checkpoint runtime loses schema CREATE afterward.
- Versioned deterministic four-year small synthetic dataset, seed 42, history through 2025-12-31.
- 1,000 customers, 200 products, 6,000 orders, 13,745 items, 5,774 payments and shipments, 582 returns, 6,000 sessions, 2,773 tickets, 600 inventory snapshots plus related dimensions/movements.
- Dataset UUID: f4b19b2c-78d0-5218-a73c-207e058c45c7.
- Generation checksum: 98fd54913223751c4185c1c98c8bab4c8d65c45a826975a2da8d601bf9ee3bd7.
- Rerunning seeding checks the checksum and actual row counts rather than duplicating/replacing records.
- Revenue uses actual PostgreSQL views, native-currency FX conversion to AED, successful refunds on refund date, exact country/category reconciliation and source SQL lineage.
- Forecast candidates: naive, seasonal naive, exponential smoothing and Random Forest. Three earlier validation folds select the method; a separate final period measures held-out performance; earlier residuals supply prediction intervals.
- Inactivity candidates: prevalence baseline, Logistic Regression and Random Forest, using point-in-time events and purged temporal cohorts. Includes probability calibration, held-out metrics and risk-times-historical-AED-value ranking.
- Actual local MLflow logging and sampled SHAP executed. These explain associations, not causal effects or retention uplift.
- LangGraph parallel workers with dependency validation, merge conflict protection, deterministic validation and immutable accepted artifacts.
- Controlled transient revenue timeout retries only revenue; accepted unrelated work is preserved. Permanent mandatory failures withhold dependent conclusions. Optional failure can return validated partial results.
- PostgreSQL checkpoint resume in a fresh Engine before judging preserves accepted outputs without rerunning successful SQL tasks. Actual operating-system process-kill recovery remains untested.
- Durable SSE sequences/replay, owner-scoped history/artifacts, cancellation requests, safe HTML/CSV/JSON downloads, dark/light UI and mobile navigation.
- Local development bypass applies only to actual loopback clients, not forwarded headers. Anonymous non-loopback execution is denied. Supabase Auth user verification code exists, but real hosted authentication is untested.

### Critical distinction

**Current orchestration is deterministic mock planning and judging.** SQL, numerical statistics, training, metrics, MLflow and SHAP are real local work. NVIDIA/OpenRouter have not been called. The API deliberately refuses real_provider activation rather than silently using mocks. Real provider adapters and autonomous LLM SQL generation are incomplete; predefined SQL templates are explicitly labelled.

## Validation evidence

Historical local checks, 2026-12-01:

- Full committed backend suite: 35 passed.
- After the pending optional-fault test was added: targeted test_resume_api suite, four passed. The complete suite was not rerun after that addition; expected total is 36, not yet a verified full-suite count.
- Latest frontend production build passed, including TypeScript checking.
- Latest three Playwright desktop/mobile tests passed, including combined forecast/customer output. Earlier committed CI has only the first two tests.
- Ruff lint/format, mypy, pip check and source secret-pattern checks passed.
- Actual reader-role denials tested: writes, DDL, private app tables, pg_sleep and temporary tables.
- Generation tests reject corrupt references, over-refunds, negative stock and payment mismatches.
- Build retains an upstream react-compiler-runtime “use no memo” bundler warning. MLflow emits a SQLAlchemy noload deprecation warning. Neither was hidden or treated as a test failure.

**Fresh verification on 2026-12-02:** [GitHub Actions run 46700890636](https://github.com/marvisrego/Autonomous-Decision-Intelligence-Platform/actions/runs/46700890636) completed successfully for 09c7a3a352bd80ab5b542e8493ef4faba9df6aa2. It verifies Ubuntu, PostgreSQL initialization/tests, frontend build and browser integration. This covers the pushed commit, not the four pending changes.

Initial measured examples were not strong performance claims: naive won one 30-day forecasting comparison, and inactivity classification had weak discrimination. Preserve measured results and limitations; never fabricate impressive metrics.

## Current machine and process state

- Windows 11 Home, Ryzen 7 6800H, approximately 16 GB RAM; hardware virtualization verified enabled.
- User reports 6 GB VRAM; that was not independently checked.
- Python 3.12.10 and Node 22.14.0 were used successfully; default system Python is 3.13, so use the project .venv.
- Docker and WSL remain absent/unavailable. WSL installation failed because administrator privileges were required. Docker winget download stalled; a direct installer attempt was rejected by execution policy. Do not retry a blocked path as a workaround without changed authorization/environment.
- Native database binaries/data are under ignored .local; Python environment is ignored .venv.
- **Fresh port check on 2026-12-02:** 5173, 8000 and 55432 were not reachable. The previous session's servers are no longer running. Do not claim the local app is currently live; restart it when continuation is authorized.
- .env, .env.local, .venv, .local/pgdata and .local/mlflow/tracking.db still exist.
- Native database previously measured approximately 27 MB before subsequent run/checkpoint history growth. Medium profile capacity remains untested.

## Secrets and configuration

Never request passwords/tokens in chat or include them in this handoff, Git, screenshots, logs, traces or exports. Preserve configured values. The root .env and .env.local are ignored. Local generated database credentials are in .env.local; do not print their contents. Settings read .env then .env.local, with environment variables overriding both. Local DB overrides may need deliberate handling before a future cloud switch.

**Fresh presence-only check on 2026-12-02:** NVIDIA_API_KEY, NVIDIA_BASE_URL, CLASSIFIER_MODEL, PLANNER_MODEL, SQL_MODEL, WORKER_MODEL, JUDGE_MODEL, QDRANT_URL, QDRANT_API_KEY and SUPABASE_URL are blank. No values were printed. The previous asynchronous request asking the user to fill NVIDIA settings received no answer before the pause.

The original brief explicitly asked for credentials, endpoints and model identifiers to be left blank for the owner to populate. Refer to [.env.example](./.env.example) for supported names. Do not assume credentials exist because the user has accounts.

## Important implementation map

| Resource | Responsibility |
| --- | --- |
| [README.md](./README.md) | Actual setup, features and limitations |
| [PLAN.md](./PLAN.md) | Milestones/checklist; some planning sections still use proposed wording |
| [DECISIONS.md](./DECISIONS.md) | Model allocation, exact dependency versions, compatibility evidence |
| [ARCHITECTURE.md](./ARCHITECTURE.md) | Approved target design, not a claim that every component exists |
| [REQUIREMENTS.md](./REQUIREMENTS.md) | Scope/acceptance criteria |
| [DATABASE_SCHEMA.md](./DATABASE_SCHEMA.md) | Target dictionary, metric contracts, synthetic methodology |
| [EVALUATION_PLAN.md](./EVALUATION_PLAN.md) | Intended five-variant evaluation and ML validation |
| [SECURITY.md](./SECURITY.md) | Target security boundaries and required tests |
| [backend/src/aegis/schema.py](./backend/src/aegis/schema.py) | Actual numbered DDL and role setup |
| [backend/src/aegis/data.py](./backend/src/aegis/data.py) | Deterministic generator and validation |
| [backend/src/aegis/database.py](./backend/src/aegis/database.py) | Local administration, load/readback and connections |
| [backend/src/aegis/providers.py](./backend/src/aegis/providers.py) | MockPlanner only; real provider work remains |
| [backend/src/aegis/engine.py](./backend/src/aegis/engine.py) | LangGraph dispatch, checks, retry and checkpoint resume |
| [backend/src/aegis/sqlguard.py](./backend/src/aegis/sqlguard.py) | SELECT AST/table/function restrictions and extraction bounds |
| [backend/src/aegis/analytics.py](./backend/src/aegis/analytics.py) | Actual revenue queries/decomposition |
| [backend/src/aegis/predictive.py](./backend/src/aegis/predictive.py) | Actual forecasting and inactivity training/evaluation |
| [backend/src/aegis/tracking.py](./backend/src/aegis/tracking.py) | Local MLflow SQLite tracking, optional dependency fallback |
| [backend/src/aegis/store.py](./backend/src/aegis/store.py) | PostgreSQL runs/events/admission/artifact ownership |
| [backend/src/aegis/api.py](./backend/src/aegis/api.py) | FastAPI, auth boundary, SSE, reports and resume |
| [frontend/src/App.tsx](./frontend/src/App.tsx) | Analyst interface and streaming client |
| [frontend/src/Charts.tsx](./frontend/src/Charts.tsx) / [ExecutionGraph.tsx](./frontend/src/ExecutionGraph.tsx) | Lazy chart/graph modules |
| [tests/](./tests) / [frontend/e2e/](./frontend/e2e) | Backend and actual browser tests |
| [.github/workflows/ci.yml](./.github/workflows/ci.yml) | SHA-pinned actions, Ubuntu/PostgreSQL checks; no deployment |
| [docs/screenshots/local-console.png](./docs/screenshots/local-console.png) | Actual captured local welcome screen |

Frontend-design is already installed at C:/Users/marvi/.agents/skills/frontend-design/SKILL.md. Its installation record identifies anthropics/skills, matching the requested skills.sh package. No duplicate install was needed. The user explicitly requested it; keep the dark analyst-console visual direction with warm amber accents and functioning controls. TypeScript setup and commit skills were also applied.

## Restart and verification commands

When the user authorizes continuation, use the existing environment/data; do not reinstall/reseed unnecessarily. From the repository root:

~~~powershell
.venv/Scripts/python.exe scripts/local_postgres.py start
.venv/Scripts/uvicorn.exe aegis.api:app --host 127.0.0.1 --port 8000
~~~

For local controlled fault UI, set FAULT_INJECTION_ENABLED=true for the API process, then start it. This was an ephemeral process environment setting in the previous session, not a permanent change to the user's .env.

Second terminal:

~~~powershell
cd frontend
npm run dev
~~~

Use http://127.0.0.1:5173 and API http://127.0.0.1:8000. Avoid adding -- --port 5173 to npm run dev on this setup: the prior invocation stripped the flag and made Vite treat 5173 as the root directory, returning 404. npm run dev alone works; direct node node_modules/vite/bin/vite.js --host 127.0.0.1 --port 5173 --strictPort also worked.

Verification from root, with database running:

~~~powershell
.venv/Scripts/pytest.exe -q --tb=no
.venv/Scripts/ruff.exe check backend tests scripts
.venv/Scripts/ruff.exe format --check backend tests scripts
.venv/Scripts/mypy.exe backend/src
.venv/Scripts/python.exe -m pip check
.venv/Scripts/python.exe scripts/check_secrets.py
~~~

Frontend, with API and Vite running:

~~~powershell
cd frontend
npm run build
npm run format:check
npm run test:e2e
~~~

Windows browser tests use installed Edge; Linux CI installs Playwright Chromium. Do not treat skipped PostgreSQL tests as verified database behavior. Universal hash-locked requirements were generated with uv 0.13.10 so Linux-only dependencies and Windows markers are captured. pip-tools host-only initial resolution was superseded for the actual locks.

## Remaining work and next sequence

1. On explicit continuation, review the four pending changes, perform relevant verification and commit/push them to dev. CI success above applies only to the earlier commit.
2. Obtain owner-filled local NVIDIA configuration; implement and verify real role adapters and supported reasoning mappings within quota. Do not claim that filling keys alone activates the currently incomplete real_provider path.
3. Implement shared provider call/token reservations, retry/fallback limits and verified free OpenRouter mappings. Keep Kimi disabled until a free supported route is confirmed.
4. Add actual autonomous schema discovery/SQL generation/correction, hybrid LLM judging and reporting, while retaining deterministic tools and hard checks.
5. Complete synthetic scenarios. Campaign_events and external_events currently have no records; marketing effectiveness and stockout-driven demand mechanisms are not generated. Known local interventions cover order intensity, electronics mix, returns and customer behavior associations. Do not claim complete scenario coverage.
6. Add XGBoost/SARIMA where justified, complete RFM presentation, customer-disjoint validation, calibration diagnostics and broader leakage/regression tests. Current candidates are listed above; planned packages do not equal implemented methods.
7. Configure and implement canonical knowledge ingestion, embeddings, new Qdrant namespace and reranking with outage behavior. Protect evaluator-only truth in .local/evaluation from all agent tools/documents.
8. Complete public authorization/quotas, bounded resource-isolated training, run deadlines, safe durable hosted artifacts, additional real fault classes and actual process-kill recovery experiments. Current cancellation is cooperative; in-flight numerical work is not terminated immediately. Current retry handling is a controlled local slice, not all production infrastructure cases.
9. Build/run the five-architecture framework and controlled ablations. The evaluation UI intentionally shows no published architecture benchmark yet. Never populate it with invented metrics or relabel mock runs as real-provider experiments.
10. Before Supabase connection/migration/seeding, obtain explicit approval of the named target/action and present reviewable migration/seed scope. Current administration CLI is local-only. Do not silently change it into a remote writer or overwrite existing data.
11. Measure real free-tier storage/memory/CPU constraints, then separately request deployment approval. Render Free fit is unresolved; no paid fallback. Dockerfiles/Compose exist but were not built locally due Docker blocker; CI used a PostgreSQL service, not a build of the application Dockerfiles.
12. Finish portfolio documentation, actual execution/failure screenshots, interview guide and factual CV/LinkedIn descriptions only after implementation evidence exists. Keep the checklist accurate and outstanding work explicit.

## Original brief and working rules

The original user attachment was a read-only snapshot at:
C:/Users/marvi/AppData/Roaming/Code/agentSessionData/147e5e1e-c2e1-46c7-ac13-d787af941b4f/attachments/ab3d6dff-0d32-4bfe-8e69-02dea412fd0d/Pasted text #1.txt

If still available, read it for the full Phase 0-17 specification; do not edit it. The seven repository documents retain the agreed design if the attachment is unavailable.

The brief requires genuine SQL/statistical/ML execution, dependency-aware parallelism, preserved successes during recovery, separate evaluator truth, actual metrics, free-tier awareness, no secret exposure and no destructive database operations without approval. Ask about major architectural changes; proceed independently on routine approved implementation. Do not stop at documentation/scaffolding once continuation is authorized. Every visible control should work, including keyboard/mobile, retry/history and downloads. Keep updates concise and avoid wasting the user's usage with unnecessary repetition or broad reruns.

No subagents were used. Current session policy forbids spawning them unless the user or applicable instructions explicitly ask for delegation.
