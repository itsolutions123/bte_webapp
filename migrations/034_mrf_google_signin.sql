BEGIN;
ALTER TABLE mrf_users ALTER COLUMN password_hash DROP NOT NULL;
ALTER TABLE mrf_users ADD COLUMN google_sub VARCHAR;
CREATE UNIQUE INDEX idx_mrf_users_google_sub ON mrf_users (google_sub);
COMMIT;
