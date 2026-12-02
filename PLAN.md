# Delivery plan

Status: architecture approved by user on 2026-12-01; implementation in progress. Updated 2026-12-02. Later continuation entries supersede earlier historical implementation snapshots.

## Objective

Build a working, fault-tolerant analytical platform with actual SQL, statistics, classical ML, forecasts, citations and measurable LangGraph recovery. NovaMart's coherent synthetic retail environment supports a credible technical portfolio demonstration across data science, ML, AI engineering and applied solutions work.

Use strictly free services, respect provider budgets and distinguish local capability from bounded hosted capability. Deliver working vertical slices rather than all scaffolding before any real execution.

## Current verified state

- [x] Read the project brief and complete structured requirements discovery.
- [x] Clone the requested repository into the existing workspace.
- [x] Switch to dev tracking origin/dev; ongoing commits/pushes authorized by the user.
- [x] Verify the existing frontend-design skill comes from anthropics/skills, the requested skills.sh package.
- [x] Inspect hardware: Windows 11 Home, Ryzen 7 6800H, approximately 16 GB RAM, hardware virtualization enabled. User reports 6 GB VRAM; not independently queried.
- [x] Verify Python 3.12 is available and Node 22.14.0/npm 10.9.2 are installed.
- [x] Resolve proposed Python pins with a Python 3.12 Windows binary-only pip dry run, and frontend pins with npm lock-only peer resolution.
- [x] Draft the seven requested planning documents and update repository navigation.
- [x] Obtain approval for this plan and its proposed defaults before implementation.

Implementation now runs locally against PostgreSQL with real SQL/statistics/training and deterministic mock orchestration. Remote services, real provider calls, architecture benchmarks and deployment have not run. See the progress record below.

## Milestones and exit criteria

| Milestone | Deliverable | Exit evidence |
| --- | --- | --- |
| M0: plan approval | Seven planning documents and resolved proposed pins | User agrees initial scope/architecture and defaults |
| M1: local foundation | Locked environments, config, API health, mock provider, local PostgreSQL | Clean setup, imports, lint/types, health/config tests; mock label visible |
| M2: business data | Migrations, roles, generator, small dataset and metric views | Deterministic generation, constraints, role denials, idempotent load/readback |
| M3: revenue vertical slice | Natural question -> SQL -> statistics -> validation -> report, minimal working UI | Real local database figures reconcile end to end with downloadable evidence |
| M4: graph reliability | Parallel dispatch, checkpoints, recovery and fault controls | Dependency/concurrency, selective retry, process-kill/resume and SSE replay tests |
| M5: forecasting | Actual trained forecasts and uncertainty | Rolling backtests and baseline comparison, no leakage |
| M6: customer intelligence | RFM, actual inactivity models and explanations | Matured labels, purged temporal tests, calibration and MLflow artifacts |
| M7: knowledge and complete UI | Qdrant/embedding/reranking, polished workspaces and authorization | Versioned citations, outage handling, ownership and all visible controls work |
| M8: evaluation | Five variants and controlled ablations | Frozen corpus, machine-readable real/mock results and reproduction commands |
| M9: free hosted demo | Approved Supabase/Qdrant/Render setup with bounded workloads | Hosted commit/health, restart durability, authenticated flow and measured memory |
| M10: portfolio handoff | Actual screenshots, architecture docs, interview guide, limitations | Fresh reproducible walkthrough and accurate CV/LinkedIn descriptions |

Build relevant tests in each milestone. Do not defer testing to the end or claim a milestone complete from file existence alone.

## Implementation checklist

### Foundation

- [x] Capture approval status and final defaults in [DECISIONS.md](./DECISIONS.md).
- [x] Create minimal backend/frontend structure and exact direct pins; generate full transitive locks.
- [ ] Verify Windows and Linux imports/builds; document any compatibility-driven version changes.
- [x] Add secret exclusions, blank .env.example and ignored .env without overwriting existing values.
- [x] Implement typed configuration, explicit mock mode, safe logging and health endpoints.
- [ ] Complete Docker/WSL setup when administrator access is available; provide a native development path while blocked.
- [ ] Add Dockerfiles/Compose for local PostgreSQL and app; keep MLflow/Qdrant local options optional to fit 16 GB RAM.
- [ ] Add GitHub Actions for relevant lint, types, tests, frontend build and secret checks, without credentials in pull-request logs.

### Database and data

- [x] Implement versioned migrations, comments, constraints, indexes and read-only roles from [DATABASE_SCHEMA.md](./DATABASE_SCHEMA.md).
- [ ] Build deterministic small/medium/large generators, scenario manifests and validation/quarantine outputs.
- [ ] Verify chronology, FX/accounting, splits, referential integrity and realistic distributions.
- [ ] Add idempotent staging/activation, stats inspection and exact-version cleanup requiring approval.
- [ ] Validate locally before requesting named remote Supabase connection/migration/seeding approval.
- [ ] Measure actual storage/index/checkpoint growth; reduce hosted data if necessary.

### Core execution

- [ ] Implement provider capability adapters, role routing, shared rate limiting and persistent usage reservations.
- [ ] Smoke-test configured model IDs, structured output, reasoning controls, embedding dimensions and reranking endpoint within quota.
- [ ] Permit only verified free OpenRouter mappings; keep Kimi escalation disabled until verified free/available.
- [ ] Implement typed plan/DAG validation, deterministic tool contracts and SQL AST plus database enforcement.
- [x] Implement numerical/statistical tools, revenue decomposition and evidence lineage.
- [x] Implement concurrency-safe reducers, artifact publication, dependency dispatch and completion barriers.
- [ ] Implement hybrid judge, classified failures, bounded backoff/corrections and selective recovery.
- [ ] Implement run leases, checkpoint reconciliation, cancellation and real SSE replay.
- [ ] Implement actual controlled backend fault injection with tester authorization.

### Predictive capabilities and retrieval

- [ ] Forecast 30/60/90 days with baselines, bounded candidates, chronological backtests and measured uncertainty.
- [ ] Implement 180-day observations/90-day inactivity labels with maturity checks and purged temporal evaluation.
- [ ] Train/evaluate baseline, Logistic Regression, Random Forest and bounded XGBoost as appropriate; select by measured validation.
- [ ] Add calibration, SHAP/local explanations, MLflow tracking and versioned model manifests.
- [ ] Generate fictional policies/metric knowledge without hidden scenario causes.
- [ ] Ingest canonical PostgreSQL documents and a new namespaced Qdrant collection; verify retrieval, reranking and outage fallback.

### Application, evaluation and hosting

- [ ] Implement Supabase Auth, ownership, global/user quotas and approved public examples.
- [ ] Build analyst workspaces, dark/light themes, real live graph, inspectable SQL/models and accessible mobile controls.
- [x] Implement HTML/CSV/JSON report downloads with accepted evidence and disclosed limitations.
- [ ] Freeze the benchmark corpus and execute deterministic regressions, then bounded real-provider trials.
- [ ] Compare five variants plus matched-model ablations; publish only actual results.
- [ ] Measure hosted memory, cold starts and small training fit before final public workload selection.
- [ ] Request separate deployment approval; verify deployed dev commit and complete hosted workflow.
- [ ] Test restart/resume, durable artifacts, auth, rate limiting and public fault permissions on the deployment.
- [ ] Add actual screenshots, runnable setup/reproduction commands, interview guide and honest project descriptions.
- [ ] Review all final acceptance criteria and list outstanding limitations explicitly.

## Working agreement

Commit/push coherent verified increments to dev, following the repository's simple imperative commit style. Do not force-push, merge into main or include secrets/generated datasets. Apply the commit skill; user authorization for ongoing dev publication is already recorded in conversation.

Keep this checklist current. Major scope/architecture changes require discussion; routine fixes within approved architecture proceed independently. Report independently verified results separately from user-reported quotas/hardware and unexecuted designs.

## Gates and blockers

- **Plan approval:** obtained on 2026-12-01. Routine local implementation is authorized.
- **Credentials:** owner supplies local configuration; no credentials in chat. Accounts exist for Supabase and Qdrant, but project/cluster identity and access are not verified.
- **Remote setup:** separate explicit authorization before connecting to or changing Supabase; no remote operations yet.
- **Models:** catalog evidence exists for several requested models, but authenticated access, off/low/high controls and free cross-provider equivalence remain untested.
- **Docker:** WSL installation failed for lack of administrator privileges; Docker download stalled and a direct installer attempt was blocked by execution policy. Do not claim installation succeeded or retry a blocked path without changed authorization/environment.
- **Free hosting:** live training and medium data capacity are unresolved until measured. Reduce configured workloads or seek an explicit scope decision; never add paid services.

## Approval request

Review [ARCHITECTURE.md](./ARCHITECTURE.md), [REQUIREMENTS.md](./REQUIREMENTS.md), [DECISIONS.md](./DECISIONS.md), [DATABASE_SCHEMA.md](./DATABASE_SCHEMA.md), [EVALUATION_PLAN.md](./EVALUATION_PLAN.md) and [SECURITY.md](./SECURITY.md). Approving this plan authorizes M1 onward locally, including routine dev commits. Remote database operations and deployment retain their separate gates.

## Implementation progress: first local vertical slice

Verified on Windows with Python 3.12.10 and Node 22.14.0. Native PostgreSQL 17.12 is running in ignored .local, isolated on loopback; Docker remains blocked. The small dataset reruns idempotently with identical checksum and readback counts. Two migrations and actual reader-role write/private-schema/function/temporary-table denial tests pass. Database size was approximately 27 MB before model-run/checkpoint history growth.

The console completes revenue, forecasting and inactivity tasks in parallel through LangGraph. Injected transient revenue failure selectively retries while preserving successful customer work. Optional knowledge failure returns validated partial results. A fresh Engine resumes a PostgreSQL checkpoint before judging without rerunning accepted SQL tasks. Actual OS process-kill recovery is still outstanding.

Forecast candidates include naive, seasonal naive, exponential smoothing and Random Forest. Inactivity candidates include prevalence, Logistic Regression and Random Forest. Held-out metrics, local MLflow and sampled SHAP have executed; XGBoost/SARIMA, customer-disjoint evaluation and broader scenario coverage remain open. Weak measured metrics are shown without promoting an unsupported performance claim.

Frontend production build and desktop/mobile browser interactions passed. Native code is linted/typed, role/security/graph/API/generation tests pass. Real provider adapters, Qdrant, production abuse controls, remote artifact storage, complete fault isolation and five-architecture evaluation are not complete. This is a working local slice, not completion of M1-M10 in full.

### Continuation on 2026-12-02

The inherited optional-fault task, checkpoint-resume UI, historical stream restart and combined forecasting/customer browser test were verified (36 backend tests, three browser tests) and pushed to dev as 1c6379c.

Added a standalone NVIDIA compatibility transport and local probe command, role model routing, bounded retries/deadline, safe failure codes, local structured-output validation and persistent shared usage reservations in schema migration 3. Reservations enforce global requests/minute and daily token estimates, per-run call/token estimates and the future OpenRouter daily cap, including failures and uncertain consumption. This is an infrastructure increment: no authenticated provider call has run, reasoning mappings remain unverified, the real analysis API remains disabled, and OpenRouter has no enabled route. Admission-time judge/reporting headroom, verified model tokenization, public per-user quotas and engine integration remain open. The core provider checklist is intentionally still incomplete.

Verification for the provider increment: 81 backend tests passed on the real local PostgreSQL, including concurrent reservations; Ruff lint/format, mypy, dependency and source secret checks passed. Migration setup reran successfully. The preceding fix commit also passed Ubuntu CI. No live provider compatibility or free-account allowance is claimed from offline tests.

### Authorized cloud-data and real-model integration

On 2026-12-02 the owner explicitly authorized uploads to the configured Supabase and Qdrant targets. The existing small synthetic dataset was uploaded with four migrations and restricted runtime roles; re-upload validated checksum/counts without reseeding. Four fictional source documents/eight canonical chunks were embedded and indexed in the existing collection with a versioned namespace, named dense/BM25 vectors, RRF fusion and NVIDIA reranking. Re-ingestion reused all eight embeddings.

Real role routing, supported native reasoning controls, bounded generated revenue SQL with independent country/category/window reconciliation, reporting, citation correction and semantic judging are implemented. All four tools in the combined workflow ran against cloud data, and checkpoint recovery reused successful work and a saved draft. Manual content review found an inactive-count misinterpretation that the model judge falsely accepted; that combined briefing is withheld, with original evidence retained. A targeted population guard and explicit summary definitions now address that error class; stronger semantic evaluation remains open. The fresh browser-submitted knowledge question passed content review. Initial provider/schema/citation failures and an exhausted-budget run remain recorded. This does not complete public deployment, five-architecture evaluation, all fault classes, resource isolation or statistical validation work. Automatic reserved headroom for the judge/report remains open.

Current verification: 120 backend tests, frontend production build, the existing browser regressions and new provider/history race coverage passed. Actual cloud role denials, private-table RLS, canonical checksums, both vector types and idempotent uploads were checked. Remote targets are approved only as recorded in the handoff; deployment still needs separate approval. The revised combined-report population guard is unit-tested and still needs another live combined run after budget headroom is available. Changed-corpus/model reindexing also needs a namespace-aware point-ID path before knowledge updates.

### Reporting and recovery continuation

- Removed aggregate NVIDIA token caps after the owner clarified that the account allowance is 40 RPM; retained the shared 30 RPM ceiling, bounded call counts, per-request context/output bounds and usage telemetry.
- Added task-scoped report fact references, exact source-sentence checks, rejected-draft audit artifacts, duplicate-task rejection, broader population guards, and question-aware semantic review. Added forecast point totals/windows to the report context without summing daily uncertainty bounds.
- Preserved evaluation failures: a question-aware judge correctly rejected a missing forecast value; another judge falsely accepted a generic research citation without the requested definitions. Manual review withheld that briefing, and a new substantive research-content guard addresses that observed failure class. This is not general semantic proof.
- Added corpus/model-aware Qdrant point namespaces, independent canonical chunk resolution, compatible legacy reads and in-memory idempotence/tamper tests. No cloud reindex was performed.
- Verified actual OS process-kill recovery after accepted SQL and before judging, with the same accepted artifact and exactly one SQL task start. In-flight numerical termination remains open.
- Customer-disjoint evaluation, remaining synthetic scenarios, broader retrieval relevance/outage evaluation, five-architecture/matched-model benchmarks, hosted authentication/admission, resource isolation and deployment remain outstanding.

Verification of this increment: 160 local backend tests, five local browser regressions, frontend build/format and lint/types/dependency/secret checks passed. Implementation commit ec4487f also passed Ubuntu CI with 160 backend and five browser tests. After an explicit reused-evidence report revalidation, fresh browser run c4f3d597-aed3-4527-9212-416e6ca7889a completed real classification/planning, four newly executed tools, reporting and judging; each tool started once, no accepted artifacts/drafts were reused, and the final briefing passed content review. This completes the targeted fresh combined-workflow revalidation, while the wider evaluation and deployment milestones remain open.
