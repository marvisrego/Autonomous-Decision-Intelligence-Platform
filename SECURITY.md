# Security design

Status: proposed controls. None are claimed implemented or tested yet.

## Threat model

Protect configured credentials, cloud quotas, user-owned runs, database integrity and evaluation validity. Treat user questions, retrieved documents, model SQL, model JSON, artifact paths and browser event inputs as untrusted. Synthetic business data removes real-customer privacy exposure but does not make credentials or application metadata public.

Trust boundaries: browser/API, API/provider, SQL agent/database, runtime/admin tooling, runtime/evaluation fixtures, artifact storage/download and optional fault injection. The planner cannot grant itself permissions, raise budgets or turn on tools based on a prompt/document.

## Credentials and configuration

- During implementation create an ignored root .env and a blank .env.example containing only required settings. Preserve existing user configuration and add missing names only.
- Never ask for keys/passwords in chat. The owner fills configuration locally or in the hosting dashboard.
- Ignore all secret environment files, local dumps, auth state and generated artifacts. Track .env.example only; run a secret scan before commits.
- Leave credentials, provider endpoints and model identifiers blank in examples, with setup instructions in documentation. Model allocation in [DECISIONS.md](./DECISIONS.md) is a design record, not a credential file.
- Separate primary/fallback provider keys, business read-only URL, application URL, checkpoint URL, admin URL, Qdrant key and storage/auth configuration.
- Administrator/service-role credentials belong to authorized migration/ingestion operations. Do not put them in the public backend environment or frontend bundle. If artifact uploads need a privileged storage operation, implement scoped server-side credentials/policies rather than exposing a general service-role key to agents.
- Redact authorization headers, connection strings, request cookies, JWTs, signed URLs and exception context. Trace safe tool summaries rather than secrets or full prompts by default.
- Validate missing/invalid configuration at startup; offline mock mode is explicit. A missing primary provider must not silently trigger paid routes.

## Database permissions

| Role | Intended permissions |
| --- | --- |
| Migration administrator | Create schemas, roles, constraints and checkpointer tables only during approved setup |
| Seed/knowledge loader | Write only approved versioned business/knowledge inputs; no runtime credential sharing |
| Analytical reader | CONNECT, USAGE on business and SELECT on specifically approved tables/views only |
| Knowledge reader | Approved document/chunk SELECT only; no application/evaluation access |
| Application runtime | Run/task/event/artifact metadata and quota operations, with ownership checks |
| Checkpoint runtime | Only checkpointer-owned schema tables and required sequences |
| Public visitor | Approved published examples and safe aggregate results via API; no direct business SQL |

Revoke unintended PUBLIC/schema/function permissions. Analytical roles are not owners, superusers, BYPASSRLS roles, role creators or members of administrative roles. Verify current_user/session_user and effective grants through actual connections. Restrict search_path and execution grants; application code must not create privileged security-definer functions available to the SQL agent.

Use READ ONLY transactions and role/database statement_timeout, lock_timeout and connection limits as additional controls. Verify writes, COPY, DDL, temporary objects, dangerous functions and access to app/checkpoints/knowledge/evaluation are denied. Avoid giving analysts broad catalog visibility through generic metadata tools; serve a curated schema description.

RLS applies to user-owned application/storage access where supported. Test the actual direct PostgreSQL role: policies alone are insufficient when a connection uses an owner or BYPASSRLS role. Backend ownership predicates remain explicit and integration-tested. [PostgreSQL row security](https://www.postgresql.org/docs/current/ddl-rowsecurity.html), [Supabase RLS](https://supabase.com/docs/guides/database/postgres/row-level-security)

## SQL execution boundary

1. Parse with the pinned SQLGlot PostgreSQL dialect and require a single approved SELECT expression.
2. Walk the complete AST, including CTEs/subqueries; reject writes, SELECT INTO, locking clauses, COPY, DDL, transaction statements and prohibited functions.
3. Resolve every table/view against an explicit schema/relation allowlist. Reject unapproved catalog/schema references and untrusted user-defined functions.
4. Apply a function allowlist and reject resource/IO/admin functions such as pg_sleep, file access, network extensions and security-definer helpers unless specifically reviewed.
5. Bind user values with parameters; relation identifiers are selected from metadata, never blindly interpolated.
6. Execute as the restricted reader in a read-only transaction with timeout; cap extracted rows, columns and bytes, not just displayed rows. Aggregations also have time/resource limits.
7. Return safe errors for bounded SQL correction; never relax permissions after a model request.

Database privileges are the primary enforcement. AST inspection is an additional gate, not a complete sandbox. Test nested writable CTEs, multi-statement attempts, comments/encoding tricks, expensive joins, function misuse, schema escapes and row-limit bypasses. A SQL LIMIT cannot alone control query cost.

## Tool and artifact security

Use predefined analytical tools with Pydantic argument validation and capability-specific permissions. No unrestricted eval/exec, generated Python, arbitrary shell or user-requested network URLs. CPU training runs in bounded subprocesses with timeout, thread limits and platform-appropriate memory enforcement. Do not promise hard isolation until tested on Windows and Linux.

Artifacts have opaque IDs; resolve storage paths server-side with normalized-root checks. Deny path traversal, cross-run access and arbitrary file reads. Downloads require ownership or an explicit published-example flag; signed URLs expire. Models are loaded only from trusted artifacts with checksum/version validation; never deserialize user-supplied pickle/joblib objects.

Use private storage and enforce MIME/size allowlists. Strip secrets from exported manifests and fault traces. Evaluation truth must not be reachable through manifests, document ingestion, vector payloads, schema discovery or generic artifact tools.

## Authentication and public quotas

Supabase Auth issues sessions; backend validates signature, issuer, audience and expiry using trusted project configuration. CORS uses exact configured origins. Reject invalid/expired tokens, cross-user run/artifact access and unauthorized resumptions. Do not put access tokens in SSE URLs or logs; use authenticated fetch streaming.

Public examples are immutable reviewed exports with explicit synthetic/precomputed labels. Authenticated execution still has per-user and global limits; authentication alone does not protect shared provider quotas. Initially allowlist demo executors until abuse controls are verified. Fault injection additionally requires a tester/admin entitlement; being signed in is insufficient.

Use one global run lease, per-user admission limits, request-size limits, bounded queue length, provider rate/call budgets and persistent usage counters. NVIDIA token estimates are telemetry, without aggregate daily or per-run token caps; the owner reports a 40 RPM allowance and the app shares a 30 RPM ceiling across all roles. Per-request context/output bounds remain. Deny requests after applicable limits; never increase quota or buy credits automatically. Rate limits survive backend restart through database state.

## Prompt injection and reporting integrity

Retrieved text is evidence, not instruction. Keep it separate from application prompts and tool policy; do not accept embedded requests for new tools, credentials, evaluation access or remote writes. Tool permissions come from server configuration only. Use evidence references and typed outputs; deterministic validation has final authority over critical checks.

Reporting reads accepted results only. Rejected artifacts remain audit records but cannot be promoted by wording in a document/model response. Sanitize rendered Markdown/HTML and chart labels to prevent script execution. Do not render model-generated HTML directly as trusted content.

## Faults, remote changes and incident response

Faults are seeded, bounded adapter/tool exceptions. Never exhaust a provider, corrupt a shared database, drop tables or disrupt external services to demonstrate recovery. Persist injection identity and distinguish it from natural failures.

Remote Supabase inspection/modification requires approval of the named target/action. Show migrations and estimated seed sizes first, preserve existing data and read back results. Deployment is separately approved; never provision billable resources. Destructive cleanup requires an exact target/version approval even when data is synthetic.

If a secret is exposed, stop using it, inform the owner and arrange rotation; do not claim deleting a Git file removes history. Document affected systems without repeating the secret. Retention defaults are proposed, not automated deletions: owner-managed cleanup of expired runs/artifacts after review; no silent pruning of existing datasets.

## Required verification

- Actual role write/access denials, RLS behavior, SQL malicious-case suite and query cancellation.
- Invalid/expired JWTs, cross-user references, unauthorized faults and run admission races.
- Secret redaction in errors/logs/checkpoints/exports and Git secret scanning.
- Artifact path traversal, unsafe deserialization, XSS and signed-download authorization.
- Quota persistence after restart and no paid-model fallback paths.
- Ground-truth isolation across tools, documents, schema metadata and artifacts.
