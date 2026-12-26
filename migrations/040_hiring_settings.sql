BEGIN;

CREATE TABLE hiring_settings (
    id SMALLINT PRIMARY KEY DEFAULT 1 CHECK (id = 1),
    stalled_days INTEGER NOT NULL DEFAULT 7 CHECK (stalled_days BETWEEN 1 AND 90),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_by_id UUID REFERENCES users(id) ON DELETE SET NULL
);

INSERT INTO hiring_settings (id) VALUES (1);

CREATE INDEX idx_candidates_stage_changed_at ON candidates (stage_changed_at);

COMMIT;
