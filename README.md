# AegisAI

AegisAI turns questions about a synthetic retail business into evidence-backed briefings. FastAPI serves a React console; LangGraph schedules revenue analysis, forecasting, customer scoring and knowledge retrieval. Reports link back to SQL results and source citations.

Visitors can ask live questions about revenue, forecasts, customers or internal knowledge without an account or a daily guest run cap. The browser keeps a private guest session for viewing its analyses. Select **Help me get started** for a data overview and AI-generated prompt ideas, then use **Back to chat** to try one. You can also type **“How can I test this app?”** directly in chat. **Watch recorded demo** opens a separate page where you can explore and download a previous workflow without starting a model call. Visitors can resume their own eligible interrupted analyses.

## What data is available?

NovaMart is a fictional retailer. Its versioned Supabase PostgreSQL dataset covers **2022–2025** in the **United Arab Emirates (AE), Saudi Arabia (SA), and United Kingdom (GB)**. Revenue comparisons use the dataset cutoff of **31 December 2025**, not today's date, and are reported in AED using synthetic exchange rates.

| Area | What's in the database |
| --- | --- |
| Sales and returns | 6,000 orders, 13,745 line items, 5,774 payments, and 582 return records. Includes order status, quantities, prices, discounts, refunds, tax and shipping fields. |
| Products and fulfilment | 200 products across Electronics, Home & Living, Fashion, Wellness, and Outdoors. Includes supplier, warehouse, inventory movement, and shipment records. |
| Customers | 1,000 fictional customers, plus shopping sessions, support tickets, product reviews, and purchase history. Customer outputs are predicted inactivity risk, not observed churn. |
| Market context | Country calendars, currency rates, campaign schedules, and business targets. |
| Internal knowledge | Fictional guides covering net revenue, customer inactivity, forecast interpretation, and evidence standards. PostgreSQL stores the canonical text; Qdrant helps retrieve relevant passages. |

The database is broader than the agent's supported workflows. Guest prompts can ask about **revenue, retention, and internal definitions**. Inventory, fulfilment, and campaign records in the catalog do not imply that the agent supports arbitrary SQL or dedicated stock, shipping, or marketing analysis.

## Prompts to try

Open the [live demo](https://autonomous-decision-intelligence-pl.vercel.app/) and paste one of these into **Ask a business question**. No account is required for these guest prompts.

| What to test | Prompt |
| --- | --- |
| Revenue and category breakdown | Which countries and product categories contributed most to the change in net merchandise revenue over the latest 90 days compared with the prior 90 days? |
| Country filter | How did net merchandise revenue in Saudi Arabia change between the latest two 90-day periods, and which categories contributed most? |
| Customer scoring | Which UAE customers should we prioritize for retention based on inactivity risk? Explain what the score means and its limitations. |
| Knowledge and citations | How do NovaMart's revenue rules treat discounts, refunds, tax, and shipping? Cite the internal definition. |
| Out-of-scope handling | Who won the 2018 FIFA World Cup? The agent should steer you back to supported NovaMart questions. |

To inspect a forecast without fitting a model, select **Watch recorded demo**. This recording includes a 30-day revenue forecast alongside revenue, customer, and knowledge results. To request a new forecast, ask for a 30-, 60-, or 90-day revenue outlook.

## Agent architecture

This is the hosted live-provider path. Vercel Workflows runs the durable phases, while LangGraph decides which tools are ready, runs independent tasks in parallel and finalizes the run.

```mermaid
flowchart TD
    UI["React console"] -->|"Question"| API["FastAPI: authenticate and queue"]
    API --> WF["Vercel Workflow: durable phases"]
    WF --> C["Classify intent · Nemotron Bolt E4B"]
    C -->|"Supported"| P["Build a typed plan · Nemotron Super VL"]
    C -->|"Unsupported"| ASK["Ask for a supported question"]

    subgraph LG["LangGraph execution"]
        P --> S["schedule: dispatch ready tasks"]
        S -->|"Send"| W["worker: run selected tools"]
        W --> R["Revenue<br/>Super VL SQL + PostgreSQL"]
        W --> F["Forecast<br/>statsmodels + scikit-learn"]
        W --> U["Customer retention<br/>RFM + scikit-learn"]
        W --> K["Knowledge<br/>Embed 1B + Qdrant + Rerank 8B"]
        R --> V["Check outputs and save accepted evidence"]
        F --> V
        U --> V
        K --> V
        V -->|"Check for remaining tasks"| S
        S -->|"Required evidence missing"| J["judge: finalize the run"]
    end

    V -.-> DB[("PostgreSQL: checkpoints and evidence")]
    S -->|"Ready to report"| D["Draft from accepted evidence<br/>Nemotron Lightning"]
    D --> H["Check figures, task references and citations"]
    H --> Q["Review whether the report answers the question<br/>Nemotron Super VL"]
    Q -->|"One revision if available"| D
    Q -->|"Final verdict"| J
    J --> OUT["Run status and available evidence, charts and report"]
    OUT --> UI
```

In hosted live mode, LangGraph pauses before `judge` while the durable workflow drafts and reviews the briefing. It then resumes `judge` with the reviewed result. If mandatory evidence is missing, no briefing is published. If the briefing cannot be validated, the run is marked partial and the checked tool results remain viewable and downloadable without unreviewed prose. Checkpoints and accepted artifacts let retries reuse successful work instead of repeating it.

### Which model does what?

These are the NVIDIA models used for the recorded live-provider setup; model IDs are configurable.

| Stage | Model | Responsibility |
| --- | --- | --- |
| Intent classification | `nvidia/nemotron-3.5-bolt-e4b` | Identifies which of the four capabilities the question needs. |
| Planning, revenue SQL and final review | `nvidia/nemotron-3.5-super-vl-120b-a12b` | Builds the task plan, proposes a bounded read-only revenue query, and reviews the briefing against the evidence and question. |
| Briefing draft | `nvidia/nemotron-3.5-lightning-30b-a3b` | Drafts the narrative with references to accepted results. The application inserts numerical values from evidence rather than asking the model to calculate them. |
| Knowledge search | `nvidia/nemotron-3.5-embed-1b` and `nvidia/nemotron-3.5-rerank-8b` | Embeds the question for hybrid retrieval in Qdrant, then reranks candidate passages. Citations resolve to canonical text in PostgreSQL. |

### What the tools compute

- **Revenue diagnostics** compare two 90-day windows and show which countries or categories contributed to the change. PostgreSQL runs the query under read-only access after SQLGlot and application checks.
- **Revenue forecasting** compares naïve and seasonal naïve baselines, exponential smoothing and a lagged random forest. It selects a method on rolling validation windows and reports held-out error for the requested 30-, 60- or 90-day horizon.
- **Customer retention** summarizes recency, frequency and monetary value (RFM), and compares logistic regression and a random forest against an inactivity baseline. It separates highest predicted inactivity risk from retention priority (risk × historical purchase value). Customer briefings use these calculated rankings and undergo the same review; customer-only CSVs export the priority rows. The scores do not measure retention uplift.
- **Knowledge retrieval** combines dense and sparse search with reranking and links the briefing to internal synthetic definitions and policies.

The chat models coordinate work and explain evidence. They do not generate the forecast, calculate customer scores, or override deterministic checks. Everything is built around synthetic data; the outputs do not establish business impact or causality.

## Deploy on Vercel

1. Import the repository from the **repository root** (not `frontend/`). Use the FastAPI preset, Python 3.12 and Node 24. The production branch is `main`; connect it only after the verified runtime commit reaches it. The build uses `uv.lock` for Python and runs `npm run build` for the frontend. Enable Fluid compute and automatic exposure of Vercel System Environment Variables. The checked-in configuration selects Singapore (`sin1`), near the existing database.
2. On the approved **existing Aegis Supabase database**, apply the additive [schema v5 migration](backend/src/aegis/runtime_migration.sql) with a database owner. It adds durable artifact and workflow ID columns without reseeding. The database must already contain the Aegis schemas, checkpoint tables, restricted roles and active dataset; this migration is not a fresh setup script. Keep the admin URL outside Vercel.
3. Add the variables from [.env.example](.env.example) to the intended Vercel environment. Set the Supabase project URL and publishable key for sign-in. Supply three restricted Postgres URLs: read-only business queries, application state and LangGraph checkpoints. Use direct or session-mode connections for the application (which uses session advisory locks), not the transaction pooler. Use only the intended hosted origin if you set `ALLOWED_ORIGINS`; frontend and API normally share an origin.
4. For live model execution, set `EXECUTION_MODE=real_provider` and fill the NVIDIA role model IDs and full endpoint URLs. Knowledge retrieval also needs the existing Qdrant collection and matching NVIDIA embedding/reranking configuration. Set `app_metadata.aegis_tester` to boolean `true` on the approved Supabase Auth user through a trusted admin interface. Do not place provider or database keys in frontend build variables. The default provider limit is 30 requests/minute and 20 calls per run.

The Vercel configuration enables guest runs with `PUBLIC_GUEST_RUNS_ENABLED=true`. This only takes effect in production with the durable workflow backend and real-provider execution. It uses the existing database schema and does not require new Supabase users.

## Verify

Open the hosted console anonymously, inspect a recording and download its report. Check `/health/live` for process liveness and `/health/ready` for database/schema readiness. Submit a revenue-only question without signing in, follow its progress and download the report. A second browser without the guest cookie must not be able to read that run. The repository's build check covers packaging and the public API; it does not prove hosted workflow delivery.

For a local recordings-only preview, use Node 24 and Python 3.12: run `uv sync --frozen --no-dev`, `npm run build`, then `uv run uvicorn app:app`. The preview does not require provider keys; starting new runs requires a configured database.
