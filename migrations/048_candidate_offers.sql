-- 048: one job offer per application.
BEGIN;

CREATE TABLE candidate_offers (
    application_id UUID PRIMARY KEY REFERENCES applications(id) ON DELETE CASCADE,
    position_title VARCHAR(150),
    basic_salary VARCHAR(100),
    other_compensations VARCHAR(1000),
    work_arrangement VARCHAR(10) CONSTRAINT ck_candidate_offers_arrangement CHECK (work_arrangement IN ('ONSITE','HYBRID','REMOTE')),
    start_date DATE,
    status VARCHAR(10) NOT NULL DEFAULT 'NOT_SENT' CONSTRAINT ck_candidate_offers_status CHECK (status IN ('NOT_SENT','SENT','ACCEPTED','DECLINED')),
    remarks VARCHAR(2000),
    updated_by_user_id UUID REFERENCES users(id) ON DELETE SET NULL,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

COMMIT;
