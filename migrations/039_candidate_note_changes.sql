BEGIN;

ALTER TABLE candidate_notes ADD COLUMN edited_at TIMESTAMPTZ;

ALTER TABLE candidate_events ADD COLUMN note_body VARCHAR(2000);

ALTER TABLE candidate_events DROP CONSTRAINT ck_candidate_events_type;
ALTER TABLE candidate_events ADD CONSTRAINT ck_candidate_events_type
    CHECK (event_type IN ('moved_to_candidates', 'stage_changed', 'moved_back',
                          'locked', 'unlocked', 'note_edited', 'note_deleted'));

COMMIT;
