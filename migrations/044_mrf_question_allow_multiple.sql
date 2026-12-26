-- 044: let a Multiple Choice MRF question accept several answers. Existing questions stay single-answer.
BEGIN;

ALTER TABLE mrf_form_questions ADD COLUMN allow_multiple boolean NOT NULL DEFAULT false;

COMMIT;
