# Architecture

Status: proposed for approval. Components below describe intended behavior, not implemented functionality.

## System

~~~mermaid
flowchart LR
    UI[React analyst workspace] -->|JWT / HTTPS| API[FastAPI admission and durable events]
    UI --> Auth[Supabase Auth]
    API --> Graph[LangGraph execution]
    Graph --> SQL[Restricted PostgreSQL queries]
    Graph --> Tools[Deterministic statistics and ML]
    Graph --> Models[NVIDIA / free OpenRouter fallback]
    Graph --> Retrieval[Qdrant and reranking]
    SQL --> Business[(Supabase business)]
    Retrieval --> Docs[(PostgreSQL knowledge)]
    API --> App[(Run ownership and events)]
    Graph --> Checkpoints[(PostgreSQL checkpoints)]
    Tools --> Artifacts[Local / private Supabase Storage]
    Tools --> MLflow[Local MLflow]
    Eval[Local evaluation runner] --> Truth[Private ground truth]
    Eval --> API
~~~

Initially use one FastAPI process and a bounded in-process execution coordinator. PostgreSQL owns durable admission leases and status across restarts. No Redis, paid worker service or always-on hosted MLflow requirement. Process interruption can stop work; persistence supports explicit resume rather than uninterrupted execution guarantees.

## Workflow and agents

~~~mermaid
flowchart TD
    Query[Query] --> Classify[Classify / clarify]
    Classify --> Planner[Typed dependency plan]
    Planner --> Data[Plan validation and data preparation]
    Data --> Dispatch[Dispatch ready tasks]
    Dispatch --> Analytics[Statistics]
    Dispatch --> Forecast[Forecasting]
    Dispatch --> ML[Features and ML]
    Dispatch --> Research[Optional knowledge]
    Analytics --> Judge[Deterministic checks plus judge]
    Forecast --> Judge
    ML --> Judge
    Research --> Judge
    Judge -->|Accepted| Report[Evidence-backed report]
    Judge -->|Retry / revise| Recovery[Bounded recovery]
    Recovery --> Dispatch
    Judge -->|Mandatory failure| Failure[Withhold dependent conclusions]
~~~

| Component | Operation | Output / permissions |
| --- | --- | --- |
| Classifier | Identify supported intent or clarification | Intent only; no database access |
| Planner | Inspect capability catalog, metrics and approved schema | Pydantic DAG, required artifacts, mandatory flags, acceptance checks and budgets |
| SQL/data | Discover schema, generate/validate SELECT, check data | Versioned extract, query lineage; read-only business role |
| Analytics | Deterministic decomposition, segmentation and tests | Statistics, effect sizes, uncertainty and chart specifications |
| ML | Point-in-time features, actual training, validation and explanations | Predictions, metrics, artifacts and MLflow references |
| Forecasting | Temporal preparation, backtests and forecast training | Baseline comparisons, horizons and uncertainty |
| Research | Retrieve IDs, resolve canonical text and rerank | Versioned citations; no evaluation access |
| Judge | Check numbers, evidence and methodology | PASS / REVISE / RETRY / FALLBACK / PARTIAL_ACCEPT / FAIL |
| Recovery | Classify failure and enforce policy | Selective retries, correction, approved fallback or terminal status |
| Reporting | Combine accepted results only | Summary, charts/tables, sources, recommendations and limitations |

LLMs choose tools and explain evidence. Predefined Python functions perform calculations, feature construction, training and deterministic checks. Recovery infrastructure is policy-driven; semantic corrections may use a model. Shared LLM choice does not make ML and statistics the same operation.

## Graph and state contracts

Use LangGraph StateGraph, typed state, reducers, conditional routing, Send dispatch and PostgreSQL checkpoints. Check exact APIs against locked dependencies during implementation. [Graph API](https://docs.langchain.com/oss/python/langgraph/graph-api), [persistence](https://docs.langchain.com/oss/python/langgraph/persistence)

Task contracts include task_id, capability, dependency IDs, required artifacts, mandatory flag, acceptance rules, deadline and budget. Reject cycles, duplicate IDs, nonexistent dependencies, unknown tools and over-budget plans. Feature preparation is an explicit ML prerequisite. Only tasks whose dependencies have accepted outputs are ready.

State contains run/thread IDs, plan/dataset versions, task statuses, artifact references, validation summaries and budgets. Never include full dataframes, model binaries, secrets or evaluation answers. Task states: PENDING, READY, RUNNING, SUCCEEDED, REJECTED, RETRY_WAIT, FAILED, SKIPPED and CANCELLED.

Reducers key results by task_id and attempt_id, merge independent updates and reject stale replacement of accepted results. Accepted artifacts are immutable; corrections create new versions. A completion barrier checks mandatory tasks and terminal outcomes before reporting.

Idempotency fingerprints include dataset version, input checksums, capability, parameters and tool version. Unique publication constraints prevent duplicate accepted artifacts. An interrupted provider call may still consume quota or be repeated; do not claim exactly-once inference.

## Persistence and resume

- One active lease per run, with heartbeat/expiry; database transactions enforce the global run cap.
- Separate checkpoint role/schema; asynchronous psycopg pool and compatible PostgreSQL checkpointer. Administrator setup is separate from runtime.
- Prefer the Supabase session pooler when direct IPv6 is unavailable. Verify TLS, role identity, search_path and prepared statements. Transaction pooling requires explicit compatibility testing. [Connection options](https://supabase.com/docs/guides/database/connecting-to-postgres)
- Expired leases mark runs INTERRUPTED. Authorized resume reconciles checkpoints, committed artifacts and unfinished attempts before dispatch.
- Persist cancellation, stop new work, propagate cooperative cancellation and terminate bounded training subprocesses.
- Preserve accepted outputs. Optional failures can produce a partial report; failed mandatory prerequisites block downstream conclusions.

## Provider routing

Follow [DECISIONS.md](./DECISIONS.md). NVIDIA is primary; OpenRouter is a configured, quota-limited fallback. Kimi semantic escalation is distinct from provider failover and disabled until a free hosted route is verified.

A shared limiter reserves capacity for every classifier, planner, worker, judge, embedding and reranking request. Include retries/regeneration. Conservatively combine global and per-model buckets until account limits are measured. Respect Retry-After and jitter. Persist daily fallback usage, including uncertain consumption after interruptions. Never multiply quotas by rotating keys.

Map requested off/low/high reasoning through provider capabilities. Unsupported settings fail validation or need an explicitly reviewed mapping. Store request configuration, usage and validation explanations, not private chain-of-thought. Never silently claim unsupported reasoning effort was applied.

## Proposed resource defaults

| Control | Local | Public free |
| --- | --- | --- |
| Active runs | 1 | 1 globally |
| Graph workers | 3, one training subprocess | 2 lightweight workers; one training subprocess only after fit test |
| NVIDIA ceiling | 30/min, below user-reported 40 RPM | Same shared ceiling |
| OpenRouter project allowance | 10/day initially | Same global cap, not per visitor |
| Provider timeout | 90 seconds | 60 seconds |
| Retries after initial attempt | 2 | 2, one central ledger |
| Semantic revisions/task | 2 | 1 |
| Run deadline | 15 minutes | 5 minutes |
| Plan tasks / graph steps | 20 / 40 | 12 / 30 |
| Total LLM calls/run | 40 including retries | 20 including retries |
| Maximum output tokens/call | 8,192, with role-specific lower caps | 4,096, with lower caps |
| SQL timeout / returned rows | 15 seconds / 10,000 | 10 seconds / 5,000 |
| Training | Small/medium, bounded candidate search | Small, no broad hyperparameter search |

Enforce input token caps before dispatch separately from output caps. Reserve judge and reporting capacity at admission. Budget exhaustion must terminate clearly rather than bypass validation. These are proposed controls, not measured guarantees.

## Data, retrieval and artifacts

PostgreSQL is the source of runtime facts and canonical documents. Filter/aggregate early and stream bounded extracts to Python. Parquet can preserve immutable worker inputs without adding another query database. Large datasets never enter model prompts.

Artifact manifests record dataset/feature/schema versions, query hash/parameters, source period, row count, checksum and producer attempt. Models additionally record splits, dependencies and training configuration. Store locally during development, in private Supabase Storage when hosted. Publish references only after upload/checksum succeeds.

Qdrant contains chunk IDs and embedding metadata; resolve canonical text in PostgreSQL. Verify actual vector dimension/distance before creating a new namespaced collection. Do not overwrite existing collections. Use a separate reranking adapter/endpoint. Optional retrieval outage degrades clearly; essential metric definitions remain available without Qdrant.

## API and frontend

Proposed routes cover health/live, health/ready, capabilities, dataset summary, create/list/get run, cancel/resume, run events, artifacts/reports and benchmark results. Fault configuration is validated during authorized admission. Health responses expose no secrets or rows.

Use authenticated fetch streaming for SSE, keeping JWTs in headers rather than URLs. Persist monotonically increasing per-run event sequences; reconnect from the last acknowledged sequence, deduplicate and replay terminal status.

Workspaces: question entry, execution graph, schema/data explorer, analytical/model results, fault playground and benchmark dashboard. React Flow reflects backend events. Support keyboard/mobile interaction, cancellation/history, real empty/error/loading states, and visible mock/precomputed labels. Use the installed frontend-design skill.

## Hosting and observability

Render Free currently has 512 MB RAM and 0.1 CPU, sleeps when idle and lacks persistent disks. Use a static frontend and one backend; larger training stays local. Hosted workloads require memory/time fit tests. [Compute](https://render.com/docs/compute-plans), [free limitations](https://render.com/docs/free)

Separate hosted dependencies from local MLflow/SHAP/training extras when appropriate. Durable events/checkpoints live in PostgreSQL, artifacts in private storage. MLflow tracks local experiments; hosted manifests can later be imported without changing execution timestamps. Optional LangSmith is off by default.

An owner-connected local worker is a possible later execution path, not a required always-on service. Do not install tunnels/services without agreement. If the smallest hosted live training exceeds limits, stop that rollout and obtain a decision on reduced public scope or explicit owner-run local execution. Keep full local capabilities and never substitute stored models while claiming fresh training.
