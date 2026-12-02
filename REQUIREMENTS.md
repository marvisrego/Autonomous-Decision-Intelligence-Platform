# Requirements

Status: proposed architecture awaiting review. Discovery completed 2026-12-01.

## Product and users

AegisAI helps a business analyst investigate NovaMart's synthetic retail performance. Technical reviewers can inspect SQL, lineage, tool outputs, model comparisons, judging and recovery. Demonstrate actual engineering and ML rather than prompt-only agent roles.

NovaMart operates in the UAE, Saudi Arabia and the UK. All identities and transactions are fictional. English is the proposed initial interface/query language. Preserve native amounts and use explicit synthetic historical currency conversion into AED for cross-country comparisons.

## Confirmed choices and proposed defaults

| Area | Confirmed | Proposed detail |
| --- | --- | --- |
| Capabilities | Revenue diagnostics, forecasting, customer intelligence | Deliver in that order |
| Questions | Free text within supported scope | Clarify ambiguous questions; reject unsupported tasks |
| Reports | Downloads; uploads deferred | HTML, CSV tables and JSON execution export |
| Database | Supabase PostgreSQL | PostgreSQL query engine; DuckDB deferred |
| Retrieval | Existing Qdrant account | Fictional internal documents; external research deferred |
| Inference | NVIDIA primary, OpenRouter fallback | Shared rate limits and free-model allowlists |
| Frontend | React/TypeScript, dark/light, live graph | Vite, Tailwind, React Flow and Recharts |
| Tracking | MLflow accepted | Local tracking; optional LangSmith disabled |
| Access | Public examples, authenticated execution | Supabase Auth and server-enforced run/fault permissions |
| Hosting | Strictly free, Render intended | Static frontend, bounded backend, external durable state |
| Recovery | Selective retry, preserve successes, partial results | Mandatory failures block dependent conclusions |
| Evaluation | Five architecture variants | Comparable tools, data, role models and budgets |

## Functional requirements

| ID | Requirement | Acceptance evidence |
| --- | --- | --- |
| FR-01 | Accept supported natural-language questions | Paraphrases route correctly; ambiguity triggers clarification |
| FR-02 | Discover approved schema metadata | Application, checkpoint and evaluation data remain inaccessible |
| FR-03 | Generate typed dependency plans | Reject cycles, duplicate IDs, unknown dependencies and excess budgets |
| FR-04 | Execute restricted read-only SQL | Approved joins work; writes fail at validator and database role boundaries |
| FR-05 | Generate coherent reproducible synthetic data | Referential, chronology, accounting and rerun checks pass |
| FR-06 | Diagnose revenue changes | SQL totals reconcile with decomposition by region/category/cohort/volume/discount/returns |
| FR-07 | Forecast 30/60/90 days | Rolling backtests, baselines, uncertainty and actual artifacts are visible |
| FR-08 | Predict inactivity and provide RFM segments | Point-in-time features, matured labels, calibrated probabilities and held-out metrics |
| FR-09 | Retrieve knowledge with citations | Qdrant IDs resolve to versioned PostgreSQL documents; no ground-truth exposure |
| FR-10 | Run workers concurrently and respect dependencies | Timed intervals overlap for independent tasks; dependent starts follow acceptance |
| FR-11 | Validate before reporting | An LLM judge cannot override critical deterministic failures |
| FR-12 | Recover selectively | Fault tests preserve accepted artifacts and avoid rerunning unrelated successes |
| FR-13 | Persist and resume runs | Process-kill/restart test reconciles unfinished attempts and accepted outputs |
| FR-14 | Stream real execution events | Reconnect replays durable events without lost terminal state or duplicate rows |
| FR-15 | Download evidence-backed reports | Exports match validated artifacts and disclose limitations |
| FR-16 | Inject controlled backend faults | Authorized injection causes actual bounded backend failures |
| FR-17 | Benchmark five variants | Reproducible exports distinguish real, mock and unexecuted cases |
| FR-18 | Enforce ownership and quotas | Deny anonymous execution, cross-user access and unauthorized faults |

## Non-functional requirements

- Prefer an explicit limitation/failure over unsupported conclusions.
- All hosted resources and model routes must be free. No automatic paid fallback or instance upgrade.
- Bound memory, CPU, rows, calls, tokens, retries, revisions and wall time. Proposed controls are in [ARCHITECTURE.md](./ARCHITECTURE.md).
- Keep dataframes and model binaries outside graph state; store typed references and safe summaries.
- Record seeds, dataset/feature versions, dependency locks, splits and model settings. Provider responses need not be deterministic.
- Never expose secrets in Git, logs, traces, bundles, URLs or downloads.
- Every visible control works, including keyboard navigation, cancellation, retry, history, downloads and mobile interactions.
- Target WCAG 2.2 AA for implemented flows, with contrast, keyboard and reduced-motion checks.
- Clearly label synthetic data, mocked execution, real provider execution, stored examples and precomputed predictions.
- Measure latency and peak memory before promising hosted training. No invented performance or availability guarantees.

## Data and ML

Use four years of deterministic history so even small development data supports seasonality tests. The medium target is approximately 25,000 customers, 2,000 products, 150,000 orders and 350,000 items, subject to measured storage. Keep smaller profiles when the free quota cannot support it.

Proposed inactivity definition: no completed purchase in the 90 days after a scoring cutoff, based on the prior 180 days of observations. Only fully matured labels enter evaluation. Eligible customers have a previous completed purchase. Call it inactivity risk, not subscription churn.

Forecasting uses chronological splits and rolling backtests. Compare simple baselines and actual trained candidates. Rank retention candidates by risk and historical value; do not claim intervention uplift without an experiment. Keep synthetic scenario truth outside agent-accessible sources.

## Initial exclusions

- Dataset uploads, arbitrary generated Python, unrestricted SQL and autonomous business writes.
- External web/news research, real customer data and payment processing.
- Fraud detection, inventory optimization, predictive CLV and supplier-risk products.
- Paid infrastructure, dedicated hosted workers, public MLflow servers and high-availability claims.
- PDF/DOCX export unless separately agreed; HTML/CSV/JSON are the proposed first downloads.

## Completion and authorization

[PLAN.md](./PLAN.md) tracks delivery. Complete only after requested capabilities are demonstrated or explicitly documented as outstanding with reproduction evidence.

Architecture approval precedes implementation. Remote Supabase connection/modification and deployment need separate authorization naming the target/action. Preserve existing credentials and data. Routine implementation and dev commits proceed independently after approval.
