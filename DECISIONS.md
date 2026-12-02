# Decisions and compatibility

Recorded 2026-12-01. The user approved the proposed plan and implementation defaults on 2026-12-01. No remote setup or runtime validation is implied.

## Decision register

| ID / status | Decision and rationale | Alternatives / trade-offs |
| --- | --- | --- |
| D01 confirmed | Fictional NovaMart retail across UAE, Saudi Arabia and UK | Supports revenue/forecast/retention depth; currencies and seasons require explicit modelling |
| D02 confirmed | Three capabilities, revenue diagnostics first | Arbitrary business analytics expands tool/evaluation scope; initially clarify unsupported requests |
| D03 confirmed | Analyst UI with technical inspection, downloads, uploads deferred | Uploads require separate schema/security workflows |
| D04 confirmed | NVIDIA inference only; OpenRouter fallback removed at user request on 2026-12-02 | Shared API key, separate full chat/embedding/reranking endpoints; global admission/backoff needed |
| D05 confirmed | Strictly free infrastructure and inference | No paid upgrades. Runtime capacity/availability can require reducing hosted workloads |
| D06 confirmed | Supabase PostgreSQL as database/query source | Interpret final PostgreSQL preference conservatively: defer DuckDB. Python bounded extracts/Parquet remain artifacts, not a second database |
| D07 confirmed | Existing Qdrant Cloud account for internal knowledge | External web research deferred; retrieval adds calls/maintenance but supports cited policies |
| D08 confirmed | 30/60/90-day forecasts; proposed 90-day inactivity definition accepted | Validate temporal windows rather than claiming subscription churn |
| D09 confirmed | React/TypeScript, dark/light, live graph and inspectable outputs | Greater UI work than a notebook, justified by execution/recovery demonstration |
| D10 confirmed | Public examples; authenticated costly execution/faults | Extra tester entitlement proposed for faults; sign-in alone does not protect shared budgets |
| D11 confirmed | MLflow works for experiment tracking | Local MLflow avoids hosted server costs; hosted manifests can be imported |
| D12 confirmed | Bounded selective recovery and five benchmark variants | More implementation/evaluation effort; needed to demonstrate actual reliability effects |
| D13 proposed | FastAPI, SSE, SQLAlchemy/Alembic, psycopg, Pydantic | SSE fits one-way progress; WebSockets deferred. Avoid full LangChain package unless a necessary integration needs it |
| D14 proposed | Supabase Auth, private Storage, isolated application/checkpoint schemas | Reuses existing provider, but permissions and storage quotas require tests |
| D15 proposed | One public run, bounded coordinator, no Redis/paid worker | Simpler/free; no high availability and strict training fit gates |
| D16 proposed | XGBoost as first boosted-tree library; Statsmodels; SHAP local | LightGBM/Prophet deferred to avoid duplicate methods and deployment weight; add only if justified by results |
| D17 proposed | English first, AED reporting currency, HTML/CSV/JSON downloads | Localization/PDF exports can follow; explicit FX/calendar semantics are mandatory now |
| D18 proposed | Python 3.12 and Node 22.14.0-compatible frontend | Both available locally; final container/runtime patch pins set at foundation implementation |

## User-selected role allocation

| Role | Requested model | Requested reasoning | Catalog ID/status |
| --- | --- | --- | --- |
| Query classifier | Bolt E4B | Off | nvidia/nemotron-3.5-bolt-e4b, NVIDIA example found |
| Planner | Nemotron 3.5 Super VL | Low | nvidia/nemotron-3.5-super-vl-120b-a12b, NVIDIA example found |
| SQL agent | Nemotron 3.5 Super VL | Low | Same Super VL ID |
| Analytics | Nemotron 3.5 Lightning | Off | nvidia/nemotron-3.5-lightning-30b-a3b, NVIDIA example found |
| ML | Nemotron 3.5 Lightning | Off | Same Lightning ID |
| Forecasting | Nemotron 3.5 Lightning | Off | Same Lightning ID |
| Research | Nemotron 3.5 Lightning | Off | Same Lightning ID |
| Judge | Nemotron 3.5 Super VL | High | Same Super VL ID |
| Reporting | Nemotron 3.5 Lightning | Off | Same Lightning ID |
| Complex semantic escalation | Kimi K3.1 Pro | Task-dependent | Self-hosted support documentation found; free hosted NVIDIA/OpenRouter route not confirmed |
| Embedding | Nemotron 3.5 Embed 1B | N/A | nvidia/nemotron-3.5-embed-1b, NVIDIA model card found |
| Reranking | Nemotron 3.5 Rerank 8B | N/A | nvidia/nemotron-3.5-rerank-8b, separate retrieval endpoint documented |

Recovery policy is deterministic, without a dedicated LLM for infrastructure errors. Semantic corrections use the applicable role model; Kimi is a conditional escalation, not automatic provider failover.

NVIDIA examples show enable_thinking for Super VL/Bolt and enable_thinking plus reasoning_budget for Lightning. These examples do not establish universal off/low/high effort controls. Validate role-specific capabilities and request bodies with real configured endpoints. Preserve requested intent, document any supported mapping and obtain agreement before changing model assignments. Do not assume a generic reasoning_effort parameter works.

Embeddings use the embedding adapter; reranking uses its model-specific retrieval adapter. Determine dimension from actual response and model documentation before creating a new collection. Never replace embedding models against an existing vector collection without reindexing. Retrieval fallback cannot reuse vectors from an incompatible model.

OpenRouter model IDs, free variants, reasoning semantics, embedding/reranking availability and same-model equivalence are unresolved. Keep each fallback mapping disabled until verified. OpenRouter currently documents free variants at 20 RPM and 50 requests/day for the base free allowance; our proposed project fallback cap is 10/day. The user initially estimated 20/day, so account-specific limits take precedence if stricter. NVIDIA 40 RPM is user-reported, not independently authenticated. [OpenRouter free model limits](https://openrouter.ai/collections/free-models/)

## Dependency verification

Direct versions below were read from official PyPI/npm registry metadata on 2026-12-01. They are proposed exact pins, not installed application dependencies. Python 3.12 Windows binary-only resolution passed with all listed Python packages together using pip install --dry-run --ignore-installed --only-binary=:all: --report. npm install --package-lock-only --ignore-scripts --no-audit --no-fund passed in a temporary directory with the frontend set and required React type/react-is peers. No runtime dependencies were installed into the project or system.

This establishes dependency metadata resolution only. Import tests, native ABI behavior, tool APIs, frontend builds, advisories and Linux/container compatibility still need implementation-stage checks. Generate committed transitive lockfiles during M1, retaining these direct pins unless concrete compatibility evidence requires a documented adjustment. Runtime/security testing can require patch changes; do not treat today's latest version as inherently verified safe.

### Python direct pins

| Package | Exact version | Planned purpose |
| --- | --- | --- |
| langgraph | 1.2.25 | Typed execution graphs |
| langgraph-checkpoint-postgres | 3.2.1 | Persistent checkpoints |
| pydantic | 2.14.4 | Structured contracts |
| pydantic-settings | 2.16.3 | Validated configuration |
| fastapi | 0.165.0 | HTTP API |
| uvicorn | 0.55.0 | ASGI server |
| openai | 3.61.0 | Configurable compatible chat/embedding client |
| psycopg[binary] | 3.3.9 | PostgreSQL driver |
| psycopg-pool | 3.3.3 | Bounded connections |
| sqlalchemy | 2.1.9 | Application persistence |
| alembic | 1.20.1 | Migrations |
| sqlglot | 30.36.0 | PostgreSQL AST validation |
| numpy | 2.5.5 | Reproducible numerical work |
| pandas | 3.1.2 | Bounded tabular analysis |
| pyarrow | 26.0.1 | Parquet artifacts |
| scipy | 1.18.1 | Statistical tests |
| scikit-learn | 1.9.1 | Baselines, training and metrics |
| statsmodels | 0.15.0 | Statistical forecasting |
| xgboost | 3.4.1 | Bounded boosted-tree candidates |
| shap | 0.54.1 | Local explanation artifacts |
| mlflow | 3.18.0 | Local experiment tracking |
| qdrant-client | 1.20.0 | Retrieval storage client |
| faker | 40.63.0 | Fictional identities |
| httpx | 0.29.0 | HTTP clients and API tests |
| tenacity | 9.2.1 | Retry timing primitives, without nested independent retry budgets |
| pytest | 9.2.0 | Tests |
| pytest-asyncio | 1.5.0 | Async tests |
| ruff | 0.17.6 | Lint/format |
| mypy | 2.4.1 | Type checking |
| pip-tools | 7.7.0 | Reproducible transitive locks |

Use separate core, analytics/training and development/MLflow requirement groups rather than installing the full local toolchain on Render. Any omitted hosted capability must be explicit and validated against the deployment acceptance gate. A Python package named docker in MLflow dependencies is a client library, not an installed Docker engine.

### Frontend direct pins

| Package | Exact version |
| --- | --- |
| react / react-dom | 19.3.1 |
| typescript | 7.0.2 |
| vite | 8.4.0 |
| @vitejs/plugin-react | 6.3.0 |
| tailwindcss / @tailwindcss/vite | 4.3.5 |
| @xyflow/react | 13.0.3 |
| recharts | 3.11.3 |
| @supabase/supabase-js | 2.120.0 |
| vitest | 5.1.2 |
| @playwright/test | 1.65.1 |

Also pin the resolved React types and react-is peers when creating the actual frontend lockfile. Registry engine requirements for Vite/plugin-react and Vitest permit Node 22.14.0. Supabase JS requires Node >=22 for this candidate version. Package peer resolution passed, but no frontend code was built.

Official registry evidence can be reproduced using https://pypi.org/pypi/PACKAGE/VERSION/json and https://registry.npmjs.org/PACKAGE/VERSION (URL-encode scoped npm names). Registry queries and dry-run reports were kept in temporary scratch space, not committed as runtime artifacts.

## Current official references

- [NVIDIA Bolt API example](https://build.nvidia.com/nvidia/nemotron-3.5-bolt-e4b)
- [NVIDIA Super VL API example](https://build.nvidia.com/nvidia/nemotron-3.5-super-vl-120b-a12b)
- [NVIDIA Lightning API example](https://build.nvidia.com/nvidia/nemotron-3.5-lightning-30b-a3b)
- [NVIDIA embedding model card](https://build.nvidia.com/nvidia/nemotron-3_5-embed-1b/modelcard)
- [NVIDIA reranking model card and distinct endpoint](https://build.nvidia.com/nvidia/nemotron-3_5-rerank-8b/modelcard)
- [NVIDIA NIM support matrix](https://docs.nvidia.com/nim/large-language-models/reference/support-matrix)
- [LangGraph Graph API](https://docs.langchain.com/oss/python/langgraph/graph-api) and [persistence](https://docs.langchain.com/oss/python/langgraph/persistence)
- [Supabase connections](https://supabase.com/docs/guides/database/connecting-to-postgres) and [quotas](https://supabase.com/docs/guides/platform/billing-on-supabase)
- [Qdrant free-cluster setup](https://qdrant.tech/documentation/cloud/create-cluster/)
- [Render compute](https://render.com/docs/compute-plans) and [free limitations](https://render.com/docs/free)
- [Frontend design package](https://skills.sh/anthropics/skills/frontend-design)

Free-tier documentation can change; verify actual account allowances before remote setup. The existing skill installation record identifies anthropics/skills and skills/frontend-design/SKILL.md, so no duplicate installation was necessary.

## Approval and unresolved checks

Architecture approval was obtained on 2026-12-01. The following are implementation verification gates rather than silently assumed facts: provider access and reasoning settings, free same-model failover, Kimi hosted availability, Qdrant vector configuration, Supabase project identity/role capabilities, final hosted dataset size, Linux imports and Render live training fit. Remote database operations and deployment each require separate approval.

## Implementation compatibility evidence

Python imports and local execution passed on Python 3.12.10; npm production build passed on Node 22.14.0. React Flow 13 no longer accepts the older colorMode prop; theme styling uses CSS variables. Graph and charts load lazily to reduce the initial JavaScript bundle.

Universal hash-locked requirements were generated using uv 0.13.10 because host-only pip compilation does not capture Linux platform dependencies reliably. This is a build-tool adjustment, not an architecture change. Linux runtime and container verification remains separate from Windows verification. Optional MLflow uses a local SQLite tracking backend, not an alternative business database.

Local schema migrations use a transactional numbered ledger with an advisory lock. Checkpointer tables are initialized by administrative setup and runtime checkpoint credentials cannot create tables afterward. The initial local stage had no Supabase writes; the subsequently authorized cloud continuation is recorded below.

## Verified cloud-data continuation, 2026-12-02

The owner subsequently authorized uploads to the configured Supabase/Qdrant targets. Four migrations and the small dataset now run on Supabase, with restricted runtime credentials in ignored .env.cloud and private-table RLS/client-role denials. Managed setup avoids database-wide PUBLIC privilege changes. The local setup retains its stronger instance-wide pg_sleep/TEMP revocations. Qdrant's existing empty AgenticCollection now holds eight versioned dense/BM25 points backed by canonical PostgreSQL text. No collection recreation or evaluator-answer upload occurred.

[Super's current API reference](https://build.nvidia.com/nvidia/nemotron-3.5-super-vl-120b-a12b/apireference) documents native none/low/high reasoning controls; authenticated low/high requests and the real workflow passed. Bolt/Lightning use tested thinking-disabled requests. [Embedding passage/query modes](https://build.nvidia.com/nvidia/nemotron-3_5-embed-1b/apireference) and the [model-specific reranking endpoint](https://build.nvidia.com/nvidia/nemotron-3_5-rerank-8b/modelcard) are implemented and exercised with the shared NVIDIA key/ledger. Unknown effort mappings are refused. Lightning's [API reference](https://build.nvidia.com/nvidia/nemotron-3.5-lightning-30b-a3b/apireference) does not document native schema output; local typed/schema/citation checks with bounded corrections enforce its reporting contract. Private reasoning is not retained.

Actual integration failures informed explicit task/citation references, a higher judge output cap within the existing 8,192-token per-call maximum, cached unpublished report drafts and abort-safe history streaming. The initial integration retained app-imposed aggregate token caps. The owner subsequently clarified that NVIDIA imposes 40 RPM, without an aggregate token allowance, and those per-run/daily token caps were removed. Token estimates and actual/uncertain usage remain telemetry; the 30 RPM shared ceiling, 20-call per-run bound and per-request input/output limits remain. Successful live runs are integration evidence, not an orchestration benchmark or proof of model quality. OpenRouter and Kimi remain disabled.

Continuation report evaluation exposed missing forecast values and a generic research citation that a model judge falsely accepted. Reports now bind numerical values to evidence references (or exact copied source sentences), include computed forecast totals/windows and country contributions, require substantive research text, and use question-aware judging with one persisted semantic correction. Rejected drafts/verdicts remain audit artifacts. The final live report revalidation explicitly reused accepted outputs from the same question/dataset/scope, with provenance events; no retraining or full fresh workflow is claimed for that evaluation. Corpus/model-aware Qdrant identities and actual local process-kill recovery before judging are verified within their documented test scope. Statistical and architecture benchmarks, in-flight isolation and hosted admission/deployment remain outstanding.

Manual content review also found a false-positive semantic judgment: the combined briefing treated the current scoring population as an observed inactive count. The briefing was withheld, the review finding was appended to the event log, and original artifacts/verdicts were retained. The reporter now receives an explicitly unknown inactive count and a targeted hard guard rejects the observed wording class. This does not make the LLM judge a formal correctness oracle; broader fact/coverage evaluation is still required. The fresh knowledge-only briefing passed content review.
