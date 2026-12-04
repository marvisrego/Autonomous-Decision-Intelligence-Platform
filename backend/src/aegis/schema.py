"""Versioned PostgreSQL DDL. All entity keys are isolated by dataset version."""

from psycopg import Connection, sql

SCHEMA_VERSION = 5

# key specification, data columns, references (column, referenced table, key)
TABLES: dict[str, tuple[str, str, list[tuple[str, str, str]]]] = {
    "countries": (
        "country_code text",
        "name text NOT NULL, currency_code char(3) NOT NULL, timezone text NOT NULL",
        [],
    ),
    "calendar": (
        "date date",
        "year smallint NOT NULL, month smallint NOT NULL CHECK(month BETWEEN 1 AND 12), weekday smallint NOT NULL",
        [],
    ),
    "categories": ("category_id uuid", "name text NOT NULL, parent_category_id uuid", []),
    "suppliers": (
        "supplier_id uuid",
        "name text NOT NULL, country_code text NOT NULL, standard_lead_days int NOT NULL CHECK(standard_lead_days>=0)",
        [("country_code", "countries", "country_code")],
    ),
    "products": (
        "product_id uuid",
        "category_id uuid NOT NULL, supplier_id uuid NOT NULL, sku text NOT NULL, name text NOT NULL, launched_at timestamptz NOT NULL, base_cost_aed numeric(18,4) NOT NULL CHECK(base_cost_aed>=0), UNIQUE(dataset_version,sku)",
        [("category_id", "categories", "category_id"), ("supplier_id", "suppliers", "supplier_id")],
    ),
    "customers": (
        "customer_id uuid",
        "country_code text NOT NULL, fictional_name text NOT NULL, synthetic_contact text NOT NULL, registered_at timestamptz NOT NULL, acquisition_channel text NOT NULL",
        [("country_code", "countries", "country_code")],
    ),
    "warehouses": (
        "warehouse_id uuid",
        "country_code text NOT NULL, name text NOT NULL, nominal_daily_capacity int NOT NULL CHECK(nominal_daily_capacity>0)",
        [("country_code", "countries", "country_code")],
    ),
    "orders": (
        "order_id uuid",
        "customer_id uuid NOT NULL, country_code text NOT NULL, ordered_at timestamptz NOT NULL, completed_at timestamptz, status text NOT NULL CHECK(status IN ('completed','cancelled','pending')), currency_code char(3) NOT NULL, shipping_amount numeric(18,4) NOT NULL CHECK(shipping_amount>=0), tax_amount numeric(18,4) NOT NULL CHECK(tax_amount>=0), CHECK(completed_at IS NULL OR completed_at>=ordered_at), CHECK(status<>'completed' OR completed_at IS NOT NULL)",
        [
            ("customer_id", "customers", "customer_id"),
            ("country_code", "countries", "country_code"),
        ],
    ),
    "order_items": (
        "order_item_id uuid",
        "order_id uuid NOT NULL, product_id uuid NOT NULL, quantity int NOT NULL CHECK(quantity>0), unit_price numeric(18,4) NOT NULL CHECK(unit_price>=0), discount_amount numeric(18,4) NOT NULL CHECK(discount_amount>=0 AND discount_amount<=quantity*unit_price), unit_cost_aed numeric(18,4) NOT NULL CHECK(unit_cost_aed>=0)",
        [("order_id", "orders", "order_id"), ("product_id", "products", "product_id")],
    ),
    "payments": (
        "payment_id uuid",
        "order_id uuid NOT NULL, status text NOT NULL, amount numeric(18,4) NOT NULL CHECK(amount>=0), currency_code char(3) NOT NULL, processed_at timestamptz NOT NULL, method text NOT NULL",
        [("order_id", "orders", "order_id")],
    ),
    "returns": (
        "return_id uuid",
        "order_item_id uuid NOT NULL, quantity int NOT NULL CHECK(quantity>0), refund_amount numeric(18,4) NOT NULL CHECK(refund_amount>=0), requested_at timestamptz NOT NULL, refunded_at timestamptz, status text NOT NULL, reason text NOT NULL, CHECK(refunded_at IS NULL OR refunded_at>=requested_at)",
        [("order_item_id", "order_items", "order_item_id")],
    ),
    "shipments": (
        "shipment_id uuid",
        "order_id uuid NOT NULL, warehouse_id uuid NOT NULL, dispatched_at timestamptz NOT NULL, promised_at timestamptz NOT NULL, delivered_at timestamptz, status text NOT NULL, CHECK(delivered_at IS NULL OR delivered_at>=dispatched_at)",
        [("order_id", "orders", "order_id"), ("warehouse_id", "warehouses", "warehouse_id")],
    ),
    "inventory_movements": (
        "movement_id uuid",
        "product_id uuid NOT NULL, warehouse_id uuid NOT NULL, occurred_at timestamptz NOT NULL, quantity_delta int NOT NULL, movement_type text NOT NULL, order_item_id uuid",
        [
            ("product_id", "products", "product_id"),
            ("warehouse_id", "warehouses", "warehouse_id"),
            ("order_item_id", "order_items", "order_item_id"),
        ],
    ),
    "marketing_campaigns": (
        "campaign_id uuid",
        "country_code text NOT NULL, channel text NOT NULL, starts_at timestamptz NOT NULL, ends_at timestamptz NOT NULL, budget_amount numeric(18,4) NOT NULL CHECK(budget_amount>=0), currency_code char(3) NOT NULL, CHECK(ends_at>=starts_at)",
        [("country_code", "countries", "country_code")],
    ),
    "campaign_events": (
        "event_id uuid",
        "campaign_id uuid NOT NULL, customer_id uuid, event_at timestamptz NOT NULL, event_type text NOT NULL, order_id uuid",
        [
            ("campaign_id", "marketing_campaigns", "campaign_id"),
            ("customer_id", "customers", "customer_id"),
            ("order_id", "orders", "order_id"),
        ],
    ),
    "customer_sessions": (
        "session_id uuid",
        "customer_id uuid, country_code text NOT NULL, started_at timestamptz NOT NULL, duration_seconds int NOT NULL CHECK(duration_seconds>=0), channel text NOT NULL, converted_order_id uuid",
        [
            ("customer_id", "customers", "customer_id"),
            ("country_code", "countries", "country_code"),
            ("converted_order_id", "orders", "order_id"),
        ],
    ),
    "support_tickets": (
        "ticket_id uuid",
        "customer_id uuid NOT NULL, order_id uuid, opened_at timestamptz NOT NULL, resolved_at timestamptz, category text NOT NULL, status text NOT NULL, satisfaction smallint CHECK(satisfaction BETWEEN 1 AND 5), CHECK(resolved_at IS NULL OR resolved_at>=opened_at)",
        [("customer_id", "customers", "customer_id"), ("order_id", "orders", "order_id")],
    ),
    "customer_reviews": (
        "review_id uuid",
        "customer_id uuid NOT NULL, order_item_id uuid NOT NULL, reviewed_at timestamptz NOT NULL, rating smallint NOT NULL CHECK(rating BETWEEN 1 AND 5), fictional_text text",
        [
            ("customer_id", "customers", "customer_id"),
            ("order_item_id", "order_items", "order_item_id"),
        ],
    ),
    "business_targets": (
        "target_id uuid",
        "country_code text NOT NULL, category_id uuid, period_start date NOT NULL, period_end date NOT NULL, metric text NOT NULL, target_value numeric(18,4) NOT NULL, currency_code char(3), CHECK(period_end>=period_start)",
        [
            ("country_code", "countries", "country_code"),
            ("category_id", "categories", "category_id"),
        ],
    ),
    "external_events": (
        "event_id uuid",
        "country_code text, starts_at timestamptz NOT NULL, ends_at timestamptz NOT NULL, public_description text NOT NULL, event_kind text NOT NULL",
        [("country_code", "countries", "country_code")],
    ),
}

EXTRA_DDL = """
CREATE TABLE business.fx_rates (
 dataset_version uuid NOT NULL REFERENCES app.datasets, date date NOT NULL,
 currency_code char(3) NOT NULL, aed_per_unit numeric(18,8) NOT NULL CHECK(aed_per_unit>0),
 PRIMARY KEY(dataset_version,date,currency_code));
CREATE TABLE business.country_calendar (
 dataset_version uuid NOT NULL, country_code text NOT NULL, date date NOT NULL,
 holiday_name text, is_business_day boolean NOT NULL, season_tag text,
 PRIMARY KEY(dataset_version,country_code,date),
 FOREIGN KEY(dataset_version,country_code) REFERENCES business.countries,
 FOREIGN KEY(dataset_version,date) REFERENCES business.calendar);
CREATE TABLE business.inventory (
 dataset_version uuid NOT NULL, product_id uuid NOT NULL, warehouse_id uuid NOT NULL,
 as_of timestamptz NOT NULL, on_hand int NOT NULL CHECK(on_hand>=0),
 reserved int NOT NULL CHECK(reserved>=0 AND reserved<=on_hand),
 PRIMARY KEY(dataset_version,product_id,warehouse_id),
 FOREIGN KEY(dataset_version,product_id) REFERENCES business.products,
 FOREIGN KEY(dataset_version,warehouse_id) REFERENCES business.warehouses);
CREATE TABLE business.shipment_items (
 dataset_version uuid NOT NULL, shipment_id uuid NOT NULL, order_item_id uuid NOT NULL,
 quantity int NOT NULL CHECK(quantity>0), PRIMARY KEY(dataset_version,shipment_id,order_item_id),
 FOREIGN KEY(dataset_version,shipment_id) REFERENCES business.shipments,
 FOREIGN KEY(dataset_version,order_item_id) REFERENCES business.order_items);
CREATE INDEX orders_date_idx ON business.orders(dataset_version,completed_at);
CREATE INDEX orders_customer_idx ON business.orders(dataset_version,customer_id,completed_at);
CREATE INDEX items_order_idx ON business.order_items(dataset_version,order_id);
CREATE INDEX returns_item_idx ON business.returns(dataset_version,order_item_id);
CREATE INDEX events_replay_idx ON app.events(run_id,sequence);
CREATE VIEW business.sales_ledger AS
 SELECT o.dataset_version, o.completed_at::date AS date, o.country_code,
 p.category_id, i.order_item_id,
 (i.quantity*i.unit_price-i.discount_amount)*fx.aed_per_unit AS net_sales_aed,
 i.quantity AS units
 FROM business.orders o JOIN business.order_items i USING(dataset_version,order_id)
 JOIN business.products p USING(dataset_version,product_id)
 JOIN business.fx_rates fx ON fx.dataset_version=o.dataset_version
  AND fx.date=o.completed_at::date AND fx.currency_code=o.currency_code
 WHERE o.status='completed'
 UNION ALL
 SELECT o.dataset_version,r.refunded_at::date,o.country_code,p.category_id,i.order_item_id,
 -r.refund_amount*fx.aed_per_unit,0
 FROM business.returns r JOIN business.order_items i USING(dataset_version,order_item_id)
 JOIN business.orders o USING(dataset_version,order_id)
 JOIN business.products p USING(dataset_version,product_id)
 JOIN business.fx_rates fx ON fx.dataset_version=o.dataset_version
  AND fx.date=r.refunded_at::date AND fx.currency_code=o.currency_code
 WHERE r.status='refunded' AND o.status='completed';
CREATE VIEW business.daily_sales AS
 SELECT dataset_version,date,country_code,category_id,sum(net_sales_aed) AS net_sales_aed,
 sum(units) AS units FROM business.sales_ledger GROUP BY 1,2,3,4;
"""


def _migrate_v1(conn: Connection, managed: bool = False) -> bool:
    """Atomic migration ledger, rejecting unknown versions rather than overwriting data."""
    conn.execute("SELECT pg_advisory_xact_lock(824019)")
    conn.execute("CREATE SCHEMA IF NOT EXISTS app")
    conn.execute(
        "CREATE TABLE IF NOT EXISTS app.schema_migrations(version int PRIMARY KEY, applied_at timestamptz NOT NULL DEFAULT now())"
    )
    versions = [row[0] for row in conn.execute("SELECT version FROM app.schema_migrations")]
    if any(v > SCHEMA_VERSION for v in versions):
        raise ValueError("Database migration version is newer than this application")
    if 1 in versions:
        return False
    conn.execute("CREATE SCHEMA business; CREATE SCHEMA knowledge; CREATE SCHEMA checkpoints")
    conn.execute("""
    CREATE TABLE app.datasets(dataset_version uuid PRIMARY KEY, seed int NOT NULL,
      profile text NOT NULL, end_date date NOT NULL, config_hash text NOT NULL,
      manifest jsonb NOT NULL, active boolean NOT NULL DEFAULT false,
      created_at timestamptz NOT NULL DEFAULT now());
    CREATE UNIQUE INDEX one_active_dataset ON app.datasets(active) WHERE active;
    CREATE TABLE app.runs(run_id uuid PRIMARY KEY,user_id text NOT NULL,question text NOT NULL,
      dataset_version uuid REFERENCES app.datasets,status text NOT NULL,execution_type text NOT NULL,
      fault text, cancel_requested boolean NOT NULL DEFAULT false,
      created_at timestamptz NOT NULL DEFAULT now(), completed_at timestamptz,
      lease_expires_at timestamptz, result jsonb,error_code text);
    CREATE TABLE app.events(run_id uuid NOT NULL REFERENCES app.runs,sequence int NOT NULL,
      event_type text NOT NULL,payload jsonb NOT NULL,emitted_at timestamptz NOT NULL DEFAULT now(),
      PRIMARY KEY(run_id,sequence));
    CREATE TABLE app.artifacts(artifact_id uuid PRIMARY KEY,run_id uuid NOT NULL REFERENCES app.runs,
      task_id text NOT NULL,attempt_id int NOT NULL,fingerprint text NOT NULL,
      checksum text NOT NULL,relative_path text NOT NULL,media_type text NOT NULL,
      metadata jsonb NOT NULL,UNIQUE(run_id,task_id,fingerprint));
    CREATE TABLE app.provider_usage(reservation_id uuid PRIMARY KEY,provider text NOT NULL,
      run_id uuid NOT NULL REFERENCES app.runs,created_at timestamptz NOT NULL DEFAULT now(),
      status text NOT NULL DEFAULT 'reserved',tokens int);
    CREATE TABLE knowledge.documents(document_id uuid NOT NULL,version int NOT NULL,
      title text NOT NULL,text text NOT NULL,checksum text NOT NULL,synthetic boolean NOT NULL,
      PRIMARY KEY(document_id,version));
    CREATE TABLE knowledge.chunks(chunk_id uuid PRIMARY KEY,document_id uuid NOT NULL,
      document_version int NOT NULL,ordinal int NOT NULL,text text NOT NULL,checksum text NOT NULL,
      FOREIGN KEY(document_id,document_version) REFERENCES knowledge.documents);
    """)
    for table, (key, columns, refs) in TABLES.items():
        keyname = key.split()[0]
        reference_sql = ",".join(
            f"FOREIGN KEY(dataset_version,{column}) REFERENCES business.{other}(dataset_version,{other_key})"
            for column, other, other_key in refs
        )
        if reference_sql:
            reference_sql = "," + reference_sql
        conn.execute(
            sql.SQL(
                f"CREATE TABLE business.{table}(dataset_version uuid NOT NULL REFERENCES app.datasets,"
                f"{key} NOT NULL,{columns},PRIMARY KEY(dataset_version,{keyname}){reference_sql})"
            )
        )
    conn.execute(EXTRA_DDL)
    conn.execute("""
    DO $$ BEGIN
      IF NOT EXISTS(SELECT 1 FROM pg_roles WHERE rolname='aegis_reader') THEN CREATE ROLE aegis_reader NOLOGIN; END IF;
      IF NOT EXISTS(SELECT 1 FROM pg_roles WHERE rolname='aegis_app') THEN CREATE ROLE aegis_app NOLOGIN; END IF;
      IF NOT EXISTS(SELECT 1 FROM pg_roles WHERE rolname='aegis_checkpoint') THEN CREATE ROLE aegis_checkpoint NOLOGIN; END IF;
    END $$;
    REVOKE ALL ON SCHEMA business,app,knowledge,checkpoints FROM PUBLIC;
    GRANT USAGE ON SCHEMA business TO aegis_reader;
    GRANT SELECT ON ALL TABLES IN SCHEMA business TO aegis_reader;
    ALTER ROLE aegis_reader SET default_transaction_read_only=on;
    ALTER ROLE aegis_reader SET statement_timeout='10s';
    GRANT USAGE ON SCHEMA app TO aegis_app;
    GRANT SELECT,INSERT,UPDATE ON ALL TABLES IN SCHEMA app TO aegis_app;
    GRANT USAGE,CREATE ON SCHEMA checkpoints TO aegis_checkpoint;
    """)
    if not managed:
        # A managed database can contain unrelated services. Never modify its
        # PUBLIC privileges or built-in function grants for the whole database.
        conn.execute("REVOKE CREATE ON SCHEMA public FROM PUBLIC")
        conn.execute("REVOKE EXECUTE ON FUNCTION pg_catalog.pg_sleep(double precision) FROM PUBLIC")
        conn.execute(
            sql.SQL("REVOKE TEMP ON DATABASE {} FROM PUBLIC").format(
                sql.Identifier(conn.info.dbname)
            )
        )
    for table_info in conn.execute(
        "SELECT table_schema,table_name,table_type FROM information_schema.tables WHERE table_schema IN ('business','app','knowledge')"
    ).fetchall():
        schema, name, kind = table_info
        object_type = sql.SQL("VIEW" if kind == "VIEW" else "TABLE")
        conn.execute(
            sql.SQL("COMMENT ON {} {}.{} IS {}").format(
                object_type,
                sql.Identifier(schema),
                sql.Identifier(name),
                sql.Literal(
                    f"AegisAI {schema} {name.replace('_', ' ')}; synthetic or execution metadata, schema v1."
                ),
            )
        )
    conn.execute("REVOKE INSERT,UPDATE ON app.schema_migrations FROM aegis_app")
    conn.execute("INSERT INTO app.schema_migrations(version) VALUES (1)")
    return True


def _migrate_v2(conn: Connection, managed: bool = False) -> bool:
    changed = _migrate_v1(conn, managed)
    if conn.execute("SELECT 1 FROM app.schema_migrations WHERE version=2").fetchone():
        return changed
    conn.execute(
        "ALTER TABLE business.categories ADD CONSTRAINT category_parent_fk FOREIGN KEY(dataset_version,parent_category_id) REFERENCES business.categories(dataset_version,category_id)"
    )
    descriptions = {
        "dataset_version": "Immutable synthetic dataset identifier; all relationships stay within a version.",
        "completed_at": "UTC time when an eligible purchase completed; null for incomplete purchases.",
        "ordered_at": "UTC time at which the synthetic order was placed.",
        "net_sales_aed": "Merchandise sales less discounts/refunds, expressed in synthetic historical AED.",
        "unit_price": "Native-currency price for one purchased unit before discount.",
        "discount_amount": "Total native-currency discount for the whole order-item row.",
        "refund_amount": "Native-currency amount refunded for this return event.",
        "aed_per_unit": "Synthetic historical AED value of one unit of native currency.",
        "fictional_name": "Faker-generated fictional identity; no real customer source.",
        "synthetic_contact": "Non-deliverable example.invalid contact address.",
        "cancel_requested": "Durable cooperative cancellation request; does not interrupt in-flight numerical work.",
    }
    columns = conn.execute(
        "SELECT table_schema,table_name,column_name,data_type FROM information_schema.columns WHERE table_schema IN ('business','app','knowledge')"
    ).fetchall()
    for schema, name, column, data_type in columns:
        description = descriptions.get(
            column,
            f"{name.replace('_', ' ')} {column.replace('_', ' ')} ({data_type}); see the versioned data dictionary.",
        )
        conn.execute(
            sql.SQL("COMMENT ON COLUMN {}.{}.{} IS {}").format(
                sql.Identifier(schema),
                sql.Identifier(name),
                sql.Identifier(column),
                sql.Literal(description),
            )
        )
    conn.execute("INSERT INTO app.schema_migrations(version) VALUES (2)")
    return True


def _migrate_v3(conn: Connection, managed: bool = False) -> bool:
    changed = _migrate_v2(conn, managed)
    if conn.execute("SELECT 1 FROM app.schema_migrations WHERE version=3").fetchone():
        return changed
    conn.execute("""
        ALTER TABLE app.provider_usage
          ADD COLUMN role text,
          ADD COLUMN model text,
          ADD COLUMN reserved_tokens int NOT NULL DEFAULT 0 CHECK(reserved_tokens>=0);
        CREATE INDEX provider_usage_created_idx ON app.provider_usage(created_at);
        CREATE INDEX provider_usage_run_idx ON app.provider_usage(run_id);
        COMMENT ON COLUMN app.provider_usage.reserved_tokens IS
          'Conservative pre-dispatch token estimate; retained after failures or interruption.';
        COMMENT ON COLUMN app.provider_usage.tokens IS
          'Reported actual usage when available, otherwise unknown; no prompt or response content.';
        INSERT INTO app.schema_migrations(version) VALUES (3);
    """)
    return True


def _migrate_v4(conn: Connection, managed: bool = False) -> bool:
    changed = _migrate_v3(conn, managed)
    if conn.execute("SELECT 1 FROM app.schema_migrations WHERE version=4").fetchone():
        return changed
    conn.execute("""
        CREATE TABLE app.knowledge_indexes(
          namespace text PRIMARY KEY, corpus_checksum text NOT NULL,
          embedding_model text NOT NULL, dimensions int NOT NULL CHECK(dimensions>0),
          chunk_count int NOT NULL CHECK(chunk_count>0),
          updated_at timestamptz NOT NULL DEFAULT now());
        GRANT SELECT,INSERT,UPDATE ON app.knowledge_indexes TO aegis_app;
        GRANT USAGE ON SCHEMA knowledge TO aegis_app;
        GRANT SELECT ON ALL TABLES IN SCHEMA knowledge TO aegis_app;
    """)
    for schema, role in [
        ("business", "aegis_reader"),
        ("app", "aegis_app"),
        ("knowledge", "aegis_app"),
    ]:
        for (table,) in conn.execute(
            "SELECT tablename FROM pg_tables WHERE schemaname=%s", (schema,)
        ).fetchall():
            conn.execute(
                sql.SQL("ALTER TABLE {}.{} ENABLE ROW LEVEL SECURITY").format(
                    sql.Identifier(schema), sql.Identifier(table)
                )
            )
            operation = sql.SQL(
                "SELECT"
                if schema in {"business", "knowledge"} or table == "schema_migrations"
                else "ALL"
            )
            conn.execute(
                sql.SQL("CREATE POLICY aegis_runtime ON {}.{} FOR {} TO {} USING (true)").format(
                    sql.Identifier(schema), sql.Identifier(table), operation, sql.Identifier(role)
                )
            )
    if managed:
        for role in ["anon", "authenticated"]:
            if conn.execute("SELECT 1 FROM pg_roles WHERE rolname=%s", (role,)).fetchone():
                for schema in ["business", "app", "knowledge", "checkpoints"]:
                    conn.execute(
                        sql.SQL("REVOKE ALL ON SCHEMA {} FROM {}").format(
                            sql.Identifier(schema), sql.Identifier(role)
                        )
                    )
                    conn.execute(
                        sql.SQL("REVOKE ALL ON ALL TABLES IN SCHEMA {} FROM {}").format(
                            sql.Identifier(schema), sql.Identifier(role)
                        )
                    )
    conn.execute("INSERT INTO app.schema_migrations(version) VALUES (4)")
    return True


def migrate(conn: Connection, managed: bool = False) -> bool:
    changed = _migrate_v4(conn, managed)
    if conn.execute("SELECT 1 FROM app.schema_migrations WHERE version=5").fetchone():
        return changed
    conn.execute("ALTER TABLE app.artifacts ADD COLUMN IF NOT EXISTS content_json text")
    conn.execute("ALTER TABLE app.runs ADD COLUMN IF NOT EXISTS workflow_run_id text")
    conn.execute("INSERT INTO app.schema_migrations(version) VALUES (5)")
    return True
