-- 045: archive MRF forms instead of deleting those with requests. Existing forms stay unarchived.
BEGIN;

ALTER TABLE mrf_forms ADD COLUMN archived_at timestamptz;

COMMIT;
