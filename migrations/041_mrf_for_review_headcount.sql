-- 041: MRF requests start as FOR REVIEW MRF; add the number of people needed.
-- Existing rows keep their status, and their headcount stays NULL.
BEGIN;

ALTER TABLE mrf_requests DROP CONSTRAINT ck_mrf_requests_status;
ALTER TABLE mrf_requests ADD CONSTRAINT ck_mrf_requests_status
    CHECK (status IN ('FOR REVIEW MRF', 'ON GOING MRF', 'PARTIALLY CLOSED MRF', 'CLOSED MRF', 'CANCELLED MRF'));
ALTER TABLE mrf_requests ALTER COLUMN status SET DEFAULT 'FOR REVIEW MRF';

ALTER TABLE mrf_requests ADD COLUMN headcount integer;
ALTER TABLE mrf_requests ADD CONSTRAINT ck_mrf_requests_headcount
    CHECK (headcount BETWEEN 1 AND 999);

COMMIT;
