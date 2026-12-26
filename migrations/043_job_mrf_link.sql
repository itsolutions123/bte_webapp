-- 043: link a job to the MRF request it fills. Existing jobs stay unlinked.
BEGIN;

ALTER TABLE jobs ADD COLUMN mrf_request_id uuid
    REFERENCES mrf_requests(id) ON DELETE SET NULL;

CREATE INDEX idx_jobs_mrf_request_id ON jobs (mrf_request_id);

COMMIT;
