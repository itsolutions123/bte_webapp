-- 037: candidate tags. Additive only.
CREATE TABLE IF NOT EXISTS candidate_tags (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    application_id UUID NOT NULL
        REFERENCES applications(id) ON DELETE CASCADE,
    name VARCHAR(30) NOT NULL,
    created_by_id UUID NULL REFERENCES users(id) ON DELETE SET NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT ck_candidate_tags_name CHECK (length(btrim(name)) > 0)
);
CREATE UNIQUE INDEX IF NOT EXISTS uq_candidate_tags_app_name
    ON candidate_tags (application_id, lower(name));
