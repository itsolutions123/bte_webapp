-- 038: candidate notes. Additive only.
CREATE TABLE IF NOT EXISTS candidate_notes (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    application_id UUID NOT NULL
        REFERENCES applications(id) ON DELETE CASCADE,
    body VARCHAR(2000) NOT NULL,
    created_by_id UUID NULL REFERENCES users(id) ON DELETE SET NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT ck_candidate_notes_body CHECK (length(btrim(body)) > 0)
);
CREATE INDEX IF NOT EXISTS idx_candidate_notes_app_created
    ON candidate_notes (application_id, created_at DESC);
