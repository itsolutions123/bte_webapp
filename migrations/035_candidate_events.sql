-- 035: candidate activity history. Additive only.
CREATE TABLE IF NOT EXISTS candidate_events (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    application_id UUID NOT NULL REFERENCES applications(id) ON DELETE CASCADE,
    actor_id UUID NULL REFERENCES users(id) ON DELETE SET NULL,
    event_type VARCHAR NOT NULL,
    from_stage VARCHAR NULL,
    to_stage VARCHAR NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT ck_candidate_events_type CHECK (event_type IN
        ('moved_to_candidates','stage_changed','moved_back','locked','unlocked'))
);
CREATE INDEX IF NOT EXISTS idx_candidate_events_app_created
    ON candidate_events (application_id, created_at DESC);
