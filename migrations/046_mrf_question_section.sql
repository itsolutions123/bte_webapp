-- 046: where each MRF question appears on the exported form. Existing questions are pre-filled by their wording.
BEGIN;

ALTER TABLE mrf_form_questions ADD COLUMN section varchar NOT NULL DEFAULT 'OTHER'
    CONSTRAINT ck_mrf_form_questions_section CHECK (section IN ('SUMMARY','REASON','COMPENSATION','JOB','REMARKS','OTHER'));

UPDATE mrf_form_questions SET section = 'SUMMARY'
 WHERE trim(question_text) IN ('Department','Brand','Brand (others)','Branch Name');
UPDATE mrf_form_questions SET section = 'REASON'
 WHERE trim(question_text) IN ('Reason for Requisition','Number of Request') OR trim(question_text) LIKE 'For Replacement%';
UPDATE mrf_form_questions SET section = 'COMPENSATION'
 WHERE trim(question_text) IN ('Basic Salary','Other Compensations','Other Compensation','Training Allowance','Training Allowances',
       'Accomodation Allowance','Accomodation Ready','Payout Schedule','Payout Schedule (Others)','Work Arragangement',
       'Working Schedule and Store Hours','Type of Employment');
UPDATE mrf_form_questions SET section = 'JOB'
 WHERE trim(question_text) IN ('Eduational Attaintment Qualification','Job Qualifications','Non-negotiable Qualifications','Job Summary');
UPDATE mrf_form_questions SET section = 'REMARKS'
 WHERE trim(question_text) = 'Other remarks/request';

COMMIT;
