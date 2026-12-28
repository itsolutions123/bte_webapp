-- 047: per-stage candidate checklist, stage attachments, optional stage on notes.
BEGIN;

CREATE TABLE candidate_checklist_items (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    stage VARCHAR NOT NULL CONSTRAINT ck_checklist_items_stage CHECK (stage IN ('initial_interview','qualifiers_exam','final_interview','requirements','background_check','onboarding','onboarded')),
    label VARCHAR(120) NOT NULL CONSTRAINT ck_checklist_items_label CHECK (btrim(label) <> ''),
    position INTEGER NOT NULL,
    is_active BOOLEAN NOT NULL DEFAULT true
);
CREATE INDEX idx_checklist_items_stage_position ON candidate_checklist_items (stage, position);

CREATE TABLE candidate_checklist_ticks (
    application_id UUID NOT NULL REFERENCES applications(id) ON DELETE CASCADE,
    item_id UUID NOT NULL REFERENCES candidate_checklist_items(id) ON DELETE RESTRICT,
    ticked_by_id UUID REFERENCES users(id) ON DELETE SET NULL,
    ticked_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY (application_id, item_id)
);

CREATE TABLE candidate_stage_files (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    application_id UUID NOT NULL REFERENCES applications(id) ON DELETE CASCADE,
    stage VARCHAR NOT NULL CONSTRAINT ck_stage_files_stage CHECK (stage IN ('initial_interview','qualifiers_exam','final_interview','requirements','background_check','onboarding','onboarded')),
    file_path VARCHAR NOT NULL,
    original_name VARCHAR(255) NOT NULL,
    uploaded_by_id UUID REFERENCES users(id) ON DELETE SET NULL,
    uploaded_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX idx_stage_files_app_stage ON candidate_stage_files (application_id, stage);

ALTER TABLE candidate_notes ADD COLUMN stage VARCHAR
    CONSTRAINT ck_candidate_notes_stage CHECK (stage IN ('initial_interview','qualifiers_exam','final_interview','requirements','background_check','onboarding','onboarded'));

ALTER TABLE candidate_events DROP CONSTRAINT ck_candidate_events_type;
ALTER TABLE candidate_events ADD CONSTRAINT ck_candidate_events_type
    CHECK (event_type IN ('moved_to_candidates', 'stage_changed', 'moved_back',
                          'locked', 'unlocked', 'note_edited', 'note_deleted',
                          'checklist_ticked', 'checklist_unticked', 'file_added', 'file_removed'));

INSERT INTO candidate_checklist_items (stage, position, label) VALUES
    ('initial_interview', 1, 'Resume reviewed'),
    ('initial_interview', 2, 'Interview scheduled'),
    ('initial_interview', 3, 'Interview notes added'),
    ('qualifiers_exam', 1, 'Exam scheduled'),
    ('qualifiers_exam', 2, 'Exam taken'),
    ('qualifiers_exam', 3, 'Score recorded'),
    ('final_interview', 1, 'Final interview scheduled'),
    ('final_interview', 2, 'Final interview done'),
    ('final_interview', 3, 'Decision noted'),
    ('requirements', 1, 'Valid government ID'),
    ('requirements', 2, 'SSS'),
    ('requirements', 3, 'PhilHealth'),
    ('requirements', 4, 'Pag-IBIG'),
    ('requirements', 5, 'TIN'),
    ('requirements', 6, 'NBI Clearance'),
    ('background_check', 1, 'Character reference checked'),
    ('background_check', 2, 'Employment history checked'),
    ('onboarding', 1, 'Contract signed'),
    ('onboarding', 2, 'Orientation scheduled');

COMMIT;
