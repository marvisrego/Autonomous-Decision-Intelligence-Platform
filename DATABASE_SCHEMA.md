# Database schema and synthetic data

Status: proposed logical schema. No migrations have run and no remote database has been connected.

## Isolation and conventions

| Schema/store | Contents | Access |
| --- | --- | --- |
| business | Synthetic operational facts, dimensions and approved analytical views | SELECT only for analytical role |
| knowledge | Canonical fictional documents, versions and chunks | SELECT for retrieval; ingestion role writes |
| app | Dataset manifests, runs, tasks, events, artifact metadata and quotas | Application role; ownership enforcement |
| checkpoints | Tables managed by the pinned LangGraph checkpointer | Checkpoint role only |
| Local evaluation store | Hidden scenarios, labels, expected answers and fault schedules | Evaluation runner only; absent from hosted agent database |
| Private object storage | Bounded Parquet extracts, models, charts and reports | Scoped application access and authorized downloads |

Use UUID entity keys and dataset_version UUID for every synthetic fact/dimension. Composite primary/foreign keys include dataset_version, preventing cross-version joins. Monetary values use numeric(18,4); quantities use integer or numeric as appropriate. Store UTC timestamptz and derive local calendar dates using each country's explicit timezone. Currency codes are ISO-style three-letter values; country codes are AE, SA and GB.

Document every table/column with SQL COMMENT statements in migrations. Use explicit NOT NULL, CHECK and foreign-key constraints. Ingest invalid source examples into a separate quarantined generation output instead of weakening core referential integrity. Safe nullable fields and flagged anomalies can remain in valid business data.

## Business dictionary

All tables below have dataset_version plus the stated key; references always include dataset_version. Columns shown are the initial required dictionary, to be expanded into migrations and machine-readable descriptions during implementation.

| Table / key | Core columns, types and relationships |
| --- | --- |
| countries / country_code text | name text, currency_code char(3), timezone text; AE/SA/GB |
| calendar / date date | year smallint, month smallint, weekday smallint; one row/day |
| country_calendar / country_code + date | holiday_name nullable text, is_business_day boolean, season_tag nullable text; country/calendar FKs |
| fx_rates / date + currency_code | aed_per_unit numeric > 0; AED rate = 1; synthetic rates clearly labelled |
| customers / customer_id UUID | country_code FK, fictional_name text, synthetic_contact text, registered_at timestamptz, acquisition_channel text |
| categories / category_id UUID | name text, parent_category_id nullable self-FK; reject hierarchy cycles |
| suppliers / supplier_id UUID | fictional_name text, country_code FK, standard_lead_days integer >= 0 |
| products / product_id UUID | category_id FK, supplier_id FK, sku unique per version, name text, launched_at timestamptz, base_cost_aed numeric >= 0 |
| warehouses / warehouse_id UUID | country_code FK, name text, nominal_daily_capacity integer > 0 |
| orders / order_id UUID | customer_id FK, country_code FK, ordered_at timestamptz, completed_at nullable timestamptz, status text, currency_code, shipping_amount numeric >= 0, tax_amount numeric >= 0 |
| order_items / order_item_id UUID | order_id FK, product_id FK, quantity integer > 0, unit_price numeric >= 0, discount_amount numeric >= 0, unit_cost_aed numeric >= 0 |
| payments / payment_id UUID | order_id FK, status text, amount numeric >= 0, currency_code, processed_at timestamptz, method text |
| returns / return_id UUID | order_item_id FK, quantity integer > 0, refund_amount numeric >= 0, requested_at timestamptz, refunded_at nullable timestamptz, status text, reason text |
| inventory / product_id + warehouse_id | as_of timestamptz, on_hand integer >= 0, reserved integer >= 0 and <= on_hand; current snapshot only |
| inventory_movements / movement_id UUID | product_id FK, warehouse_id FK, occurred_at timestamptz, quantity_delta integer, movement_type text, order_item_id nullable FK |
| shipments / shipment_id UUID | order_id FK, warehouse_id FK, dispatched_at timestamptz, promised_at timestamptz, delivered_at nullable timestamptz, status text |
| shipment_items / shipment_id + order_item_id | quantity integer > 0; bridges split shipments and prevents duplicated order-item totals |
| marketing_campaigns / campaign_id UUID | country_code FK, channel text, starts_at/ends_at timestamptz, budget_amount numeric >= 0, currency_code |
| campaign_events / event_id UUID | campaign_id FK, customer_id nullable FK, event_at timestamptz, event_type text, order_id nullable FK |
| customer_sessions / session_id UUID | customer_id nullable FK, country_code FK, started_at timestamptz, duration_seconds integer >= 0, channel text, converted_order_id nullable FK |
| support_tickets / ticket_id UUID | customer_id FK, order_id nullable FK, opened_at timestamptz, resolved_at nullable timestamptz, category text, status text, satisfaction nullable smallint 1..5 |
| customer_reviews / review_id UUID | customer_id FK, order_item_id FK, reviewed_at timestamptz, rating smallint 1..5, fictional_text nullable text |
| business_targets / target_id UUID | country_code FK, category_id nullable FK, period_start/end date, metric text, target_value numeric, currency_code nullable |
| external_events / event_id UUID | country_code nullable FK, starts_at/ends_at timestamptz, public_description text, event_kind text; observable synthetic events only |

Chronology validation covers registration <= order, launch <= item sale, order <= payment/shipment/completion, delivery before review where applicable, return request after purchase and refund after request. Completed orders require completed_at; point-in-time features include only events available by cutoff. Discounts cannot exceed quantity * unit_price. Partial shipment/return quantities cannot exceed purchased quantity, and cumulative refunds cannot exceed the refundable paid item amount. Reconcile payment/refund totals without conflating revenue with cash flow. Cross-row quantity and time constraints use ingestion validation plus suitable triggers/constraints where justified.

## Application and knowledge dictionary

| Table | Key fields and responsibility |
| --- | --- |
| app.datasets | dataset_version PK, seed, profile, generation/config hash, date range, manifest checksum, row counts, byte measurements, status |
| app.runs | run_id PK, user_id, dataset_version, question, architecture/config version, state, lease owner/expiry, deadline, budgets, created/completed timestamps |
| app.tasks | run_id + task_id PK, capability, dependency IDs, mandatory flag, state, accepted_attempt_id; graph validation enforces dependency integrity |
| app.task_attempts | run_id + task_id + attempt_id PK, input fingerprint, model/tool configuration, timestamps, usage, failure class, validation decision |
| app.events | run_id + sequence PK, event type, safe payload, emitted_at; indexed for replay |
| app.artifacts | artifact_id PK, run/task/attempt FKs, dataset version, checksum, media type, private location, lineage and validation status; unique publication fingerprint |
| app.provider_usage | provider + UTC date + reservation_id PK, run/attempt FK, reserved/consumed/uncertain calls and tokens |
| app.benchmark_manifests | evaluation_id PK, architecture/model/data/tool versions, execution type, result artifact reference, recorded_at |
| knowledge.documents | document_id + version PK, dataset_version, title, document_type, source_uri, effective_from/to, checksum and synthetic flag |
| knowledge.chunks | chunk_id PK, document_id/version FK, ordinal, canonical text, checksum, embedding model/dimension and Qdrant collection version |

An experiment's hidden answer labels are not stored in app.benchmark_manifests or downloadable agent traces. Expose only finalized safe metrics to the benchmark dashboard.

## Indexes and analytical views

- Index orders by version/date, version/customer/date and version/country/date. Index order_items by order and product; returns by item/refund date.
- Index sessions, tickets, campaign events and inventory movements by version/entity/time. Index all frequently joined foreign-key columns.
- Enforce unique SKU and event sequence keys. Add partial indexes for active runs and current accepted artifacts.
- Limit index count after measuring storage and EXPLAIN plans; foreign keys alone do not automatically create referencing-column indexes.
- Expose approved views for daily net sales, category/region sales, order-level fulfilled amounts, return rates and point-in-time customer observations.
- Pre-aggregate each one-to-many relationship before combining payments, returns, shipments and items to avoid revenue fan-out.
- Historical stockout analysis uses movements/daily reconstructed availability, never the current inventory snapshot as a past feature.

## Metric contracts

| Metric | Definition |
| --- | --- |
| Gross merchandise sales | Sum quantity * unit_price for eligible completed orders, excluding tax/shipping; discounts excluded here |
| Net merchandise sales | Gross minus item discounts minus successful item refunds, converted at the relevant sales/refund event date |
| Sales date semantics | Operational sales are attributed to completed-order date; refunds reduce the refund event date. UI labels this operational metric, not statutory recognized revenue |
| Eligible order | Synthetic lifecycle state completed; cancelled/pending orders do not enter sales. Payment reconciliation is a separate quality check |
| Order value | Eligible net booked item value at purchase divided by eligible order count, with later refunds shown separately to avoid ambiguous AOV |
| Repeat purchase rate | Customers with >= 2 eligible purchases in stated window / customers with >= 1; label window explicitly |
| Return rate | Returned units / purchased units for the same matured purchase cohort; report incomplete observation windows |
| RFM | Days since latest eligible purchase, count and net purchase value in prior 180 days, using only cutoff-available information |
| Inactivity label | No eligible purchase in the next 90 days after cutoff, for a customer with a prior purchase; require label maturity |
| Retention priority | Calibrated inactivity probability combined with historical contribution/value and stated policy; not causal treatment uplift |

Specify FX rate source, time basis, inclusion status, grain, numerator/denominator and missing-value handling in each metric's machine-readable contract. Empty denominators yield unavailable, not fabricated zero percentages. Use decimal SQL checks for accounting and declared tolerances when comparing floating-point model output.

## Synthetic generation

| Profile | Customers | Products | Orders | Items | Intended location |
| --- | --- | --- | --- | --- | --- |
| Small | 1,000 | 200 | 6,000 | ~14,000 | Local tests and initial hosted fit tests |
| Medium target | 25,000 | 2,000 | 150,000 | ~350,000 | Local benchmark; hosted only after capacity approval |
| Large | Configurable multiples of medium | Configurable | Configurable | Configurable | Local scalability experiments only |

All profiles cover four years with configurable end date and seed 42 default. Child event tables have explicit configurable caps; do not create unlimited sessions/campaign clicks. Use independent seeded random streams so changing one generator does not scramble all entities.

Generate heterogeneous customer propensity/value, skewed product popularity, regional/category effects, seasonality, holidays, acquisition channels and marketing responses. Drive inventory, fulfillment, engagement, complaints and later repurchase from shared latent/customer and observed event processes. Use non-uniform distributions and realistic time lags. Preserve natural variability so scenarios are detectable without being encoded as obvious labels.

Controlled scenarios cover revenue decline (marketing, stock availability, repeat frequency, returns), inactivity associated with delays/complaints/disengagement, seasonal demand, operational disruption and anomalous transactions. The generator records seeds, interventions, affected entities/windows and expected aggregate deltas in a separate local evaluation manifest. Business tables contain observable consequences, not hidden cause names or answer-bearing descriptions.

Create independent training/development and held-out scenario seeds/configurations. Ground truth establishes the synthetic generating mechanism; observed agent findings must still distinguish accounting decomposition, association and causal claims. Correlation with an injected intervention does not justify universal real-world causality.

## Loading, capacity and lifecycle

Future CLI commands must support validate-config, migrate, generate, validate-data, load, inspect-stats and isolated-version cleanup. These are required capabilities, not existing commands.

Generate and validate all inputs before loading; use parameterized COPY/batch inserts with a dataset version. Stage in bounded transactions, validate then atomically activate the dataset manifest. Reruns for the same version/config are idempotent; changed configuration creates a new version. Never drop or overwrite existing user datasets.

Measure table/index bytes, checkpoints, app events and artifact storage after the small load. Supabase documents a 500 MB Free database allowance; disk allocation is not the same as that quota. Reserve headroom for application/checkpoints rather than using the whole allowance for synthetic rows. Proposed local operating budget: 300 MB business data/indexes, 100 MB metadata/checkpoints, 100 MB reserve, revised downward if the account already uses capacity. [Supabase billing](https://supabase.com/docs/guides/platform/billing-on-supabase)

Remote connection, migration and seeding await explicit authorization after a target project/configuration is supplied locally. Provide dry-run counts, measured size estimates, SQL migration review and post-load readback/role tests. Cleanup requires explicit approval naming the exact dataset version and artifacts; no silent pruning of existing data.
