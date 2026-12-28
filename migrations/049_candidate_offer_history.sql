-- 049: history of changes to a job offer.
BEGIN;

CREATE TABLE candidate_offer_history (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    application_id UUID NOT NULL REFERENCES applications(id) ON DELETE CASCADE,
    actor_user_id UUID REFERENCES users(id) ON DELETE SET NULL,
    changes JSONB NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX ix_candidate_offer_history_application ON candidate_offer_history (application_id, created_at DESC);

COMMIT;
