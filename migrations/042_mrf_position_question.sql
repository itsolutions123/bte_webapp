-- 042: locked "Job Position Title" question on every MRF form.
-- Marks the existing question where there is one; otherwise adds it as first.
BEGIN;

ALTER TABLE mrf_form_questions ADD COLUMN is_position boolean NOT NULL DEFAULT false;

UPDATE mrf_form_questions SET is_position = true
    WHERE question_text = 'Job Position Title' AND question_type = 'OPEN_ENDED' AND is_required;

UPDATE mrf_form_questions SET display_order = display_order + 1
    WHERE form_id NOT IN (SELECT form_id FROM mrf_form_questions WHERE is_position);

INSERT INTO mrf_form_questions (id, form_id, question_type, question_text, is_required, display_order, is_position)
    SELECT gen_random_uuid(), f.id, 'OPEN_ENDED', 'Job Position Title', true, 1, true
    FROM mrf_forms f
    WHERE NOT EXISTS (SELECT 1 FROM mrf_form_questions q WHERE q.form_id = f.id AND q.is_position);

CREATE UNIQUE INDEX idx_mrf_form_questions_one_position
    ON mrf_form_questions (form_id) WHERE is_position;

COMMIT;
