-- 036: candidate lock. Additive only.
ALTER TABLE candidates
    ADD COLUMN IF NOT EXISTS locked_at TIMESTAMPTZ NULL,
    ADD COLUMN IF NOT EXISTS locked_by_id UUID NULL REFERENCES users(id) ON DELETE SET NULL;
