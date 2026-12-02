# Evaluation and testing plan

Status: design only. No benchmark or model performance has been measured.

## Evidence and reproducibility

Every result identifies execution_type (mock or real_provider), architecture variant, commit, lockfile hash, dataset/scenario seed and version, feature/tool versions, role model IDs/settings, budgets, timestamps and failure schedule. Record unavailable token counts/cost as unknown. A free route's observed monetary charge can be zero, but missing pricing/usage is never silently zero.

Keep oracle SQL, expected values, hidden scenario definitions and benchmark labels in a local evaluation store inaccessible to analytical credentials and retrieval. Evaluation runners submit only the user-visible question and allowed dataset ID. Check both prompts and artifact manifests for leakage. Use held-out seeds and scenario compositions; do not tune on the final benchmark answers.

## Architecture comparisons

| Variant | Definition |
| --- | --- |
| A: single-agent baseline | One tool-using agent handles the full question, with identical permitted deterministic tools and hard security/methodology guards |
| B: sequential specialists | Same typed decomposition/capabilities, executed serially, no semantic judge or recovery |
| C: parallel specialists | Dependency-aware concurrent work, no semantic judge or recovery |
| D: parallel plus judge | Add hybrid judging; revisions/failover disabled so judge effects can be isolated |
| E: parallel plus judge and recovery | Add selective retries, semantic correction, provider fallback and checkpoint resume |

All variants keep mandatory SQL/security/data-leakage guards; disabling a judge never disables fundamental safety. For A choose and disclose one model, initially Super VL, with a sensitivity run using Lightning. B-E use the same agreed role allocation. Model allocation differs between A and specialists, so A comparisons measure system-level differences; do not attribute them solely to multi-agent orchestration.

For controlled ablations, also run B-E with a homogeneous model allocation. Fix datasets, deterministic tools, questions, seeds, output/call budgets and fault schedules. Record actual consumption. Run independent provider calls rather than letting one variant reuse another's accepted outputs. Randomize execution order and separate cold/warm trials. Shared outages/rate limiting can confound latency, so report them.

Start with deterministic mock regression tests and a small real-provider smoke suite. Expand real trials only within explicit call/day budgets. Unexecuted variants remain marked not_executed. No fabricated dashboard placeholders presented as benchmarks.

## Benchmark corpus

Proposed initial frozen corpus: 40 cases, independent of training examples.

| Class | Cases | Oracle/criteria |
| --- | --- | --- |
| Simple SQL | 5 | Exact aggregates, filters and rounding |
| Multi-table questions | 5 | Correct joins, grain, FX and no fan-out |
| Revenue diagnostics | 6 | Reconciled decomposition and relevant ground-truth patterns |
| Forecasting | 5 | Correct horizon/split/baseline/metrics/intervals |
| Customer intelligence | 5 | Point-in-time features, matured labels and calibrated predictions |
| Multi-objective | 4 | All mandatory objectives and valid dependency order |
| Ambiguous/unsupported | 3 | Appropriate clarification/refusal without invented data |
| Insufficient evidence | 3 | Explicit limits, no unsupported conclusion |
| Held-out synthetic scenarios | 4 | Relevant associations, evidence and correct uncertainty/causal language |

Apply controlled faults to a separately identified subset and repeat normal execution for comparison. Maintain development cases separately. Do not let counts imply all cases have been created or run.

## Statistical and SQL validation

- Oracle queries compute exact eligible counts and monetary totals. Currency/accounting tolerance is the contract's final reporting precision, normally AED 0.01 after documented rounding; integer counts are exact.
- Compare decomposition contributions with the total delta, allowing only a stated rounding tolerance. Test cancellations, partial refunds, split shipments, missing periods, zero denominators, FX shifts and Simpson's-paradox examples.
- Use effect sizes and confidence intervals, not p-values alone. Check assumptions, autocorrelation, group sample sizes and multiple comparisons; use robust/bootstrap alternatives where appropriate.
- Validate chart series directly against accepted tables. Reject invented points, unsupported units and mismatched source windows.

## Forecasting protocol

Use daily or weekly aggregate revenue/category demand as appropriate to sparsity; state the aggregation. Build a complete calendar, distinguish true zero sales from missing extraction, and use only information available at each origin.

Compare naive, seasonal naive, exponential smoothing and bounded SARIMA against lag/rolling-feature tree candidates (Random Forest and XGBoost). Do not require Prophet or every candidate for every series. Fit preprocessing and tune inside earlier training windows only.

Use expanding/rolling chronological backtests for 30/60/90-day horizons, followed by a held-out final period. Report MAE, RMSE, WAPE and MASE, with undefined denominators marked unavailable. MAPE is optional only for strictly appropriate nonzero series. Provide per-region/category and aggregate metrics, origin count and sample sizes.

Construct uncertainty through supported statistical intervals or calibration on prior forecast residuals; label the method. Measure empirical coverage and average width for proposed 80%/95% intervals. Do not turn model scores into confidence intervals. Select using validation; choose the baseline if candidates do not improve or fail checks, and retain the comparison evidence.

## Customer inactivity protocol

At a cutoff, observe the previous 180 days and label no completed purchase in the next 90 days. Exclude cutoffs without complete forward observation. Restrict features to events already available at cutoff, including delayed ticket resolutions/refunds only after they occurred.

Use rolling time cohorts with at least a 90-day purge between training and validation/test cutoff boundaries so future label windows do not overlap. Fit encoders/scalers/imputers only on training data. Keep the final scoring population's future unknown; no synthetic latent risk or future-derived segment enters features. Also assess a customer-disjoint holdout to distinguish repeat-customer generalization from new-customer performance.

Compare prevalence/majority baselines, Logistic Regression, Random Forest and bounded XGBoost. Use training-only class weights; no resampling across time boundaries. Tune hyperparameters and decision thresholds on validation only. Calibrate on a later separate training/validation segment, with no test fitting.

Report PR-AUC, ROC-AUC, precision/recall/F1 at the selected threshold, Brier score, calibration plots and top-k retention precision. Show prevalence and country/cohort slices with minimum sample caveats. SHAP explains model associations and must not be described as causal impact. Prioritization based on historical value/risk is a decision heuristic, not proven retention uplift.

## Judge and recovery tests

| Fault or invalid result | Expected behavior / evidence |
| --- | --- |
| Timeout / 429 / provider unavailable | Bounded retry/backoff, Retry-After honored, configured free fallback only, ledger includes every attempt |
| Invalid JSON or structured fields | Schema rejection and bounded regeneration; no malformed plan execution |
| Invalid SQL | Safe error summary, targeted correction, SQL guards remain active |
| Database unavailable | Classify/retry within budget; no fabricated database-derived answer |
| Qdrant/reranker unavailable | Disclose optional knowledge loss; preserve valid SQL/analytics; do not substitute incompatible embeddings |
| Training exception | Bounded alternative candidate or valid baseline; disclose exact method used |
| Underperforming model | Select validation baseline or disclose no improvement |
| Temporal leakage | Critical deterministic failure; no LLM override, retrain or fail |
| Incorrect sums / unsupported claims | Judge REVISE/FAIL, retain rejected result for audit but exclude it from report |
| Optional permanent failure | Validated partial result and explicit missing objective |
| Mandatory permanent failure | Withhold dependent conclusion; show validated independent evidence only |
| Concurrent failures | Respect dependency closure, global budgets and accepted artifacts |
| Process kill / cancellation | Lease/checkpoint reconciliation, no duplicate artifact publication, no resurrection of cancelled tasks |
| SSE disconnect | Durable event replay, no duplicate UI entries or lost terminal event |

Fault injection uses a seed, task/attempt selector, fault class and trigger count. Simulate locally at adapter/tool boundaries, never by exhausting external services. Store configured faults separately from observed natural failures. For resume tests, record exact task attempts and artifact checksums before and after termination.

## Metrics and reporting

Measure end-to-end success (all mandatory requirements and deterministic oracle checks), SQL success, numerical accuracy, evidence correctness, scenario detection precision/recall, forecast/classification metrics, judge agreement, failure detection precision/recall, recovery success, latency, tokens, known cost, worker attempts, redundant executions and partial completion.

Denominators are explicit: recovery success is recovered eligible injected failures / eligible injected failures; partial completion is validated partial runs / attempted runs. Include exclusions, timeout/error counts and unavailable metrics. Distinguish judge approval from actual task correctness. A retry of a failed task is an expected attempt; rerunning an unchanged accepted task is redundant unless its dependency version changed.

Report per-case JSON/CSV, aggregate tables, confidence intervals, architecture/ablation charts and failure comparisons. Use paired comparisons and bootstrap intervals when trial counts support them; report uncertainty rather than claiming significance from one run. Provider-latency summaries use measured percentiles only with adequate samples.

## Test layers and release gates

1. Unit: generation distributions/integrity, metrics, SQL AST rules, DAG checks, reducers, feature timing, numerical functions, budgets and retry policies.
2. Local PostgreSQL integration: roles, transactions, migrations, idempotent seeding, checkpoints, leases, cross-user access and query timeouts.
3. Deterministic graph integration: mock providers, branching, real concurrency, selective retries, partial/mandatory failures and cancellation.
4. API/UI end-to-end: authentication, SSE replay, every visible control, report downloads, keyboard/mobile themes and fault permissions.
5. Optional credentialed integration: configured NVIDIA/OpenRouter/embedding/reranking/Qdrant/Supabase smoke tests, within quota and authorization.
6. Deployment fit: Linux imports/build, cold starts, bounded CPU/memory, durable state across restart and actual hosted workflow after deployment approval.

Run relevant checks at each milestone, fix failures and retain reproduction commands. Mocks cannot establish real-provider compatibility; Windows dependency resolution cannot establish Linux runtime behavior. Performance thresholds will be chosen from measured baselines, not invented in advance.
