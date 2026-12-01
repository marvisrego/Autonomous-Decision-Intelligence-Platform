# AegisAI: Autonomous Decision Intelligence Platform

A portfolio platform planned to combine revenue diagnostics, forecasting and customer intelligence for NovaMart, a fictional retailer operating in the UAE, Saudi Arabia and the UK.

**Status: requirements discovered; proposed architecture awaiting approval. Implementation has not started.** No application, trained models or benchmark results are claimed yet.

## Agreed direction

- Deliver revenue diagnostics first, followed by forecasting and customer inactivity prediction.
- Use LangGraph, Supabase PostgreSQL, Qdrant Cloud, NVIDIA primary inference, OpenRouter fallback and MLflow.
- Build a React/TypeScript analyst interface with live execution events, inspectable evidence, dark/light modes and downloadable reports.
- Public visitors view examples; authenticated users request bounded analyses and authorized fault experiments.
- Use strictly free tiers, with Render as the intended deployment target subject to measured resource limits.

## Planning documents

| Document | Contents |
| --- | --- |
| [PLAN.md](./PLAN.md) | Milestones, implementation checklist and approval boundary |
| [REQUIREMENTS.md](./REQUIREMENTS.md) | Scope, requirements and acceptance criteria |
| [ARCHITECTURE.md](./ARCHITECTURE.md) | Agents, scheduling, persistence, API and hosting |
| [DECISIONS.md](./DECISIONS.md) | Decisions, alternatives, model routing and dependency compatibility |
| [DATABASE_SCHEMA.md](./DATABASE_SCHEMA.md) | Schema, metrics and synthetic generation methodology |
| [EVALUATION_PLAN.md](./EVALUATION_PLAN.md) | ML validation, controlled experiments and benchmark reporting |
| [SECURITY.md](./SECURITY.md) | Database roles, SQL restrictions, authentication and secrets |

Detailed implementation defaults are proposals until plan approval. No remote database connection, schema change or deployment has been performed.

## Target demonstration

> Why has revenue declined over the past three months, what is expected next quarter, and which customers should we prioritize for retention?

The intended answer combines actual SQL results, deterministic statistics, evaluated model outputs and citations. Statistical associations must not be presented as proven causes.

## Workflow and current limitations

Commit and push verified increments to dev. Do not merge into main, force-push or commit credentials. Setup commands will be added when the corresponding components work.

Provider access, reasoning controls, free fallback equivalence and cloud capacity require verification. Docker and WSL are not installed: WSL installation required administrator privileges, and a direct Docker installer attempt was blocked by the execution policy. Full training on Render Free is not guaranteed.
