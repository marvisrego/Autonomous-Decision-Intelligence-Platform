-- Run once on the existing Aegis database before enabling the Vercel runtime.
-- Additive only: no dataset, role, policy, credential or existing artifact is removed.
BEGIN;
ALTER TABLE app.artifacts ADD COLUMN IF NOT EXISTS content_json text;
ALTER TABLE app.runs ADD COLUMN IF NOT EXISTS workflow_run_id text;
COMMENT ON COLUMN app.artifacts.content_json IS
  'Canonical checksum-verified JSON for durable hosted artifacts; null means a legacy local file.';
COMMENT ON COLUMN app.runs.workflow_run_id IS
  'Vercel durable workflow identifier; never a user authentication credential.';
INSERT INTO app.schema_migrations(version) VALUES (5) ON CONFLICT (version) DO NOTHING;
COMMIT;
