# Database Schema: BTE Careers

## 1. Core Tables

**`brands`**
- `id` (UUID, Primary Key)
- `slug` (String, Indexed in the model; unique PER BUSINESS UNIT in the DB through `ux_brands_unit_slug`, see the 2026-11-08 decision below) - e.g., "sapporo", "tsg"
- `name` (String) - e.g., "TSG", "PR", "SAPPORO"
- `archived_at` (Timestamp with time zone, Nullable, Indexed `idx_brands_archived_at`) - NULL = active; set = archived (migration 013, applied 2026-10-21). Archiving a brand cascades in one transaction: every non-archived job of that brand gets the same archive action (unlike forms, which block with 409 while jobs still use them). Archived brands are hidden from the sidebar metadata. No unarchive endpoint exists for brands or forms.
- `business_unit_id` (UUID, Foreign Key -> business_units.id, Nullable, Indexed `idx_brands_business_unit_id`) - DECIDED 2026-11-04 (user chose option B); migration 017 applied to the live DB and verified 2026-11-04 (`\d brands` shows the column, FK and index; all 9 existing brands are NULL); `Brand.business_unit_id` added to `app/models.py` (no index declared in the model, the migration owns it). The business unit this brand belongs to. NULL = not assigned yet, so every existing brand keeps working. Jobs stay under brands (`jobs.brand_id` is unchanged).
- DECIDED 2026-11-04 (user): brands are permanently deleted, not archived, from the UI (`DELETE /api/v1/admin/brands/{brand_id}`, verified live). `jobs.brand_id` has a foreign key to `brands`, so a brand with any job, archived or not, cannot be deleted (409). (Superseded 2026-11-08: `ix_brands_slug` was dropped by migration 020; see the per-unit rule below.) An archived brand still holds its name and slug inside its business unit, because the unique indexes ignore `archived_at`; deleting the row frees them. `brands.archived_at` and the archive endpoint stay in the schema and backend, unused by the UI.
- DECIDED 2026-11-04 (user): renaming a brand (`PATCH /api/v1/admin/brands/{brand_id}`, verified live) regenerates `slug` from the new name, like forms. a slug or name clash inside the same business unit returns 409 (the rule was global until 2026-11-08, see below). DECIDED 2026-11-08 (user, option A): brand name and slug are unique per business unit, not globally, so "Pares Retiro" can exist under both Franchise and In-house as two separate brands with separate ids and jobs. Migration 020 (applied to the live DB 2026-11-08, verified by `pg_indexes` read-back) dropped the global unique index `ix_brands_slug` and added `ux_brands_unit_slug` ON brands (business_unit_id, slug) and `ux_brands_unit_lower_name` ON brands (business_unit_id, lower(name)). `create_brand` and `rename_brand` scope their clash check to the same business unit; verified live by curl 2026-11-08. NULL `business_unit_id` never clashes in a unique index (every live brand has a unit and create requires one; not tested). KNOWN MISMATCH: `Brand.slug` in `app/models.py` still has `index=True`, but the live DB has no plain index on `brands.slug` (only the composite unique one); harmless because migrations are applied by hand. The public jobs API returns `brand_name` and `brand_slug` only, so two same-name brands look identical there (website paused, not verified). State after the 2026-11-04 cleanup: 6 brands, all active (PR, Sapporo, TSG under Franchise; IT, Vacancies under Head Office; KALEX under In-house); no archived brands remain.

**`business_units`** (migration 017 applied to the live DB and verified 2026-11-04 (`\d business_units`); model `BusinessUnit` in `app/models.py`; Franchise and In-house were created in a browser test; Head Office was inserted as a one-time data change on 2026-11-04 with the user's explicit OK (verified by query: exactly three rows, Franchise, Head Office, In-house, none archived; the 9 brands still NULL); `POST /api/v1/admin/business-units` exists but the UI no longer calls it)
- `id` (UUID, Primary Key)
- `slug` (String, Unique, Indexed) - generated server-side from `name`, never changes on rename (no rename endpoint exists for business units; brand slugs do regenerate on rename). Since 2026-11-08 two unit names no longer match their slugs: slug `franchise` has name "Project / Franchise" and slug `in-house` has name "Store Operations".
- `name` (String, Not Null) - exactly three rows (decided 2026-11-04, approved design). Renamed 2026-11-08 by a one-off UPDATE on `name` only (user, option A, verified by read-back): "Head Office", "Project / Franchise" (was "Franchise") and "Store Operations" (was "In-house"). Brand names repeat across units by design (see `brands`). Head Office was inserted as a one-time data change on 2026-11-04 after the user confirmed, no schema change.
- `archived_at` (Timestamp with time zone, Nullable, Indexed `idx_business_units_archived_at`) - NULL = active. Archiving a business unit is NOT designed yet (no endpoint, no cascade rule).
- Relationship: one business unit has many brands (`brands.business_unit_id`); a brand has many jobs. The Brands sidebar section was removed on 2026-11-04 after all brands were assigned to units; the sidebar section (heading BUSINESS UNIT since 2026-11-08, groups collapsible) is the only brand list.
- Not in this table yet: logo (needs Security's file-storage rules first).

**`jobs`**
- `id` (UUID, Primary Key)
- `brand_id` (UUID, Foreign Key -> brands.id)
- `form_id` (UUID, Foreign Key -> forms.id, nullable, Indexed) - The shared form applicants answer for this job. Many jobs can use one form.
- `slug` (String, Indexed, NOT unique since migration 005) - e.g., "marketing-oic". A label only, generated from the title; the id is the job identifier and titles may repeat.
- `title` (String) - e.g., "Cashier", "Marketing OIC"
- `description` (Text, nullable) - the job description. DECIDED 2026-10-15, NOT implemented yet: it will hold cleaned HTML from a rich text editor (same column, no migration). Existing rows are plain text until converted. See API_CONTRACT.md "Job description format" and SECURITY.md section 6.
- `requirements` (Text, nullable) - the Requirements part of the public job posting (migration 005). DECIDED 2026-10-15, NOT implemented yet: it will hold cleaned HTML from a rich text editor, same as `description` (same column, no migration). Existing rows are plain text until converted. See API_CONTRACT.md "Job description format" and SECURITY.md section 6.
- `pass_threshold` (Integer) - e.g., 75 (Percentage required to pass)
- `pooling_threshold` (Integer) - e.g., 70
  - DECIDED 2026-10-14 (user): the pass/fail thresholds belong on the form, not on the job, and will be set up later. Migration 005 (applied 2026-10-14) made both columns NULLABLE so a job can be created without them. They are NOT dropped (dropping is destructive and needs explicit confirmation). UPDATED 2026-10-15 (user): the thresholds that count live on the form (see `forms`) and apply to every job that uses it; once that is implemented these job columns are never read. PROPOSED, NOT implemented: until then, scoring in `app/routers/public.py` fails on apply while they are NULL.
- `is_active` (Boolean, Nullable in the DB; the API returns false for NULL) - the publish state (decided 2026-10-14): true = published (shown on the public board); false = draft or unpublished (stored the same way). Set by the Publish / Save as draft dropdown when a job is created or edited (decided 2026-10-16, user; replaces the earlier rule that an edit forces false).
- `created_at` (Timestamp with time zone, Nullable, no default; the API returns null when empty; leading column after brand_id in `idx_jobs_brand_created`) - stored in UTC; API responses show it in PHT (+08:00), see API_CONTRACT.md Global Rules (Timestamps). The same convention applies to every timestamp column.
- `expires_at` (Timestamp with time zone, Nullable since migration 029, Indexed `idx_jobs_expires_at`) - EXPIRY DISABLED 2026-11-24 (user): nothing reads or writes this column now, the model default is removed, new jobs get NULL and old values are kept. The rest of this entry is the OLD design, kept for history: every job got a 30-day expiry on creation (app-level: `created_at` + 30 days, not a DB default/trigger). The Renew button sets a new `expires_at` via a manual date picker (future timestamp only, 422 otherwise; see API_CONTRACT.md). Expiry hides a job from public endpoints only (`is_active = true AND expires_at > now()`) — it does NOT archive the row; the admin job list/detail keeps showing it with a computed `is_expired` flag. Migration 009 (applied 2026-10-16) added this column and backfilled all existing jobs to `created_at` + 30 days (8/8 rows verified live).
- `archived_at` (Timestamp with time zone, Nullable, Indexed `idx_jobs_archived_at`) - DECIDED 2026-10-16 (user): mirrors `forms.archived_at` exactly (migration 003) — NULL = active; set = archived. A deliberate, separate admin action from expiry (Archive button): pulls the job out of the brand's active job list into Archive, same semantics as forms. Independent of `expires_at` — a job can be expired and not archived (the default end state), or archived before or after expiring. Migration 009 (applied 2026-10-16).
- `location` (String, nullable, no index) - DECIDED 2026-10-16 (user); migration 011, applied 2026-10-16 (existing jobs are NULL). Free text for the job location, e.g. "Remote in Manila". The API trims it, stores an empty value as NULL and rejects more than 150 characters (enforced by the API, not the DB). Shown on the job list cards and in the job detail "Job details" block.
- `pay_information` (String, nullable, no index) - DECIDED 2026-10-16 (user); migration 011. Free text, same rules as `location`. A NULL shows as "Pay information not provided" on the website.
- `job_type` (String, nullable, no index) - DECIDED 2026-10-16 (user, option A); migration 011. A fixed list validated by the API: Full-time, Part-time, Onsite (see API_CONTRACT.md "Job details fields"). There is no DB CHECK on purpose, so a new value is a contract and code change, not a migration.
- `employee_classification` (String, nullable, no index) - DECIDED 2026-11-24 (user); migration 028, applied 2026-11-24 (existing jobs are NULL). HR-only, never returned by the public API. A fixed list validated by the API: Rank and File, Supervisory, Managerial (see API_CONTRACT.md "Employee Classification"). There is no DB CHECK on purpose, same as `job_type`.

**`applicants`**
- `id` (UUID, Primary Key)
- `first_name` (String)
- `last_name` (String)
- `email` (String, Unique, Indexed)
- `phone` (String, Indexed) - shown as "Contact number" in the UI
- `address` (String, nullable) - migration 008, applied to the live DB 2026-10-15. A fixed field collected on step 1 of the apply flow (not a form question).
- `gender` (String, nullable) - migration 008, applied 2026-10-15. A fixed step 1 field. Sensitive: Security decides who may see it and how long it is kept (SECURITY.md update pending).
- `date_of_birth` (Date, nullable) - migration 008, applied 2026-10-15. A fixed step 1 field. Decided by the user: the date of birth is stored, not an age; the applicant page shows the age calculated from it. Sensitive PII: Security decides access and retention.
- `created_at` (Timestamp)

## 2. Forms, Questions & Points

**`forms`** (shared template: many jobs can use one form, e.g. PR and TSG jobs answer the same form)
- `id` (UUID, Primary Key)
- `slug` (String, Unique, Indexed) - e.g., "general-screening"; used in API paths such as /forms/{form_slug}/jobs/{job_id}; admin page URLs use the form id (/admin/forms/{form-UID})
- `name` (String, Not Null) - e.g., "IT Recruitment"
- `created_at` (Timestamp)
- `archived_at` (Timestamp with time zone, Nullable, Indexed `idx_forms_archived_at`) - NULL = active; set = archived (migration 003, applied 2026-10-13). Archived forms are hidden from the sidebar and the default forms list, appear only under Archive > Forms, and keep their slug reserved. A form can't be archived while any job still uses it (`jobs.form_id`).
- `pass_threshold` (Integer, nullable) - PROPOSED 2026-10-15, not migrated yet (migration 009). The percentage a job's score must reach to PASS. It applies to every job that uses this form. Range 0-100, enforced by the API.
- `pooling_threshold` (Integer, nullable) - PROPOSED 2026-10-15, not migrated yet (migration 009). A score at or above this but below `pass_threshold` is POOLING. Must not exceed `pass_threshold`.
- A form with NULL thresholds cannot score applications: applying to a job that uses it returns 409 (PROPOSED default, pending Structure confirmation).

Each job points to at most one form through `jobs.form_id`. The applicant picks a job from the website posting and answers that job's form.

**`parameters`** (LEGACY - kept for now, no longer used by forms; retire in a separate confirmed step)
- `id` (UUID, Primary Key)
- `slug` (String, Unique, Indexed)
- `name` (String)
- `description` (Text)

**`job_questions`** (the questions of a form; table name kept for now to limit migration, a rename to form_questions is a later step)
- `id` (UUID, Primary Key)
- `form_id` (UUID, Foreign Key -> forms.id, Not Null) - REPLACES job_id
- `parameter_id` (UUID, Foreign Key -> parameters.id, **nullable**) - Legacy link, optional
- `display_order` (Integer, Not Null) - Sequence in the one-question-at-a-time wizard
- `question_type` (String, Not Null) - One of `YES_NO`, `MULTIPLE_CHOICE`, `OPEN_ENDED`
- `question_text` (String)
- `options` (JSONB, nullable) - `MULTIPLE_CHOICE`: array of 3 or more `{"id": "string", "text": "string"}` objects; `id` is a stable, server-assigned identifier (not shown to applicants) that `answer_points.answer_value` and applicant answers reference, so it must not change when an option is edited. `YES_NO`: array of exactly 2 label texts, `options[0]` is the display label for answer `YES` and `options[1]` for `NO`; null falls back to the labels Yes / No. `OPEN_ENDED`: null
- `is_hard_requirement` (Boolean) - Must be false for `OPEN_ENDED`
- `is_required` (Boolean, Not Null) - PROPOSED 2026-10-14, not migrated yet. The applicant must answer this question to submit. Backfill for existing rows: true for `YES_NO` and `MULTIPLE_CHOICE`, false for `OPEN_ENDED`. Not the same as `is_hard_requirement` (which auto-fails a wrong answer); `is_hard_requirement` true requires `is_required` true.
- `field_key` (String, nullable) - PROPOSED 2026-10-14 (Option A, chosen by the user), not migrated yet. Marks a "standard" element: one of `address`, `gender`, `date_of_birth` (name, email and contact number stay fixed fields on apply, not form elements); NULL for ordinary questions. `question_type` is unchanged and must be `OPEN_ENDED`; `field_key` cannot change after create. A question with a `field_key` is excluded from scoring (not in the divisor, no FAIL row, `is_hard_requirement` must be false). On submit its value is saved as an ordinary answer AND copied to the matching `applicants` column. At most one question per `field_key` per form (partial unique index on (form_id, field_key) WHERE field_key IS NOT NULL, to be created in the same migration).
- `correct_answer` (JSONB, nullable) - DECIDED 2026-11-07 (user, Option A), column APPLIED and VERIFIED LIVE 2026-11-07 (migration 019, applied with docker exec psql, no backup; all 19 existing questions are NULL, so none is scored yet). The API and the apply flow do not read or write it yet (PROPOSED, NOT implemented). The answer key, set per form by the form creator. `YES_NO`: the JSON string "YES" or "NO". `MULTIPLE_CHOICE`: a non-empty array of accepted option `id`s from `options`. NULL means the question is not scored. `OPEN_ENDED` is always NULL. The key lives on the question, so it is per form: to score the same questions differently for another job, create another form with the same questions and assign it to that job.
- `expected_answer` (String, nullable) - LEGACY: still defined in app/models.py (line 97). Scoring does not read it. Whether it exists in the live DB is UNVERIFIED. Dropping it is destructive and needs your explicit confirmation.

**`answer_points`** - SUPERSEDED 2026-11-07 by `job_questions.correct_answer` (per-form key, user decision). The table was never migrated and is NOT to be built. `job_id`, FAIL rows and the suggested fit are dropped. The text below is kept for history only. (the admin cheat sheet: what each answer choice is worth)
- `id` (UUID, Primary Key)
- `question_id` (UUID, Foreign Key -> job_questions.id, Not Null, Indexed)
- `answer_value` (String, Not Null) - `YES` or `NO` for YES_NO; the chosen option's `id` (from `job_questions.options`) for MULTIPLE_CHOICE
- `job_id` (UUID, Foreign Key -> jobs.id, Not Null) - PROPOSED 2026-10-15, not migrated yet (migration 010 creates the table). The job this row applies to. Pass/fail is set PER JOB (decided 2026-10-15): the same answer can fail one job and pass another. The job must use the question's form (`jobs.form_id` = `job_questions.form_id`), enforced by the API.
- `target_type` (String, Not Null) - `FAIL` is the only value for now (the column stays so other targets can be added later). A FAIL row marks that answer choice as failing for that job.
- The BRAND target, `brand_id` and `points` are dropped from the design (2026-10-15): the score is the percent of scored questions with no FAIL row for the job, so weighted points would have no effect. They can be added later if wanted.
- One answer choice may have several rows, one per job it fails (e.g. fails Cashier but passes Store Supervisor). A unique key on (question_id, answer_value, job_id) is PROPOSED.
- `OPEN_ENDED` questions have no rows: the applicant's full text is stored and never scored.

Form scoring rules (DECIDED 2026-11-07; read-time score IMPLEMENTED and VERIFIED LIVE 2026-11-07, see API_CONTRACT.md Score lines):
- A scored question is a `YES_NO` or `MULTIPLE_CHOICE` question whose `correct_answer` is not NULL. All other questions are ignored.
- An answer is correct when it equals `correct_answer` (YES_NO), or when the chosen option `id` is in the `correct_answer` array (MULTIPLE_CHOICE).
- Score = correct answers / scored questions the applicant answered, as a whole-number percent, rounded half up with integer math, (200*c + n) // (2*n), never Python round() (it rounds halves to even); 1 of 3 = 33, 2 of 3 = 67, 1 of 8 = 13 (rounding rule is an ASSUMPTION, unconfirmed). An applicant with no scored answers has score null (shown as a dash).
- The score is calculated on read from the applicant's saved answers and the form's current key (ASSUMPTION, Option B, user did not choose a timing option). `applications.calculated_score` is not used by this design.
- Scoring does not change `status`. Thresholds, `is_required` and `is_hard_requirement` stay PROPOSED as written; `is_hard_requirement` depended on FAIL rows and is ON HOLD until Structure redefines it.
- Everything below that mentions `answer_points`, FAIL rows, `job_id` keys or the suggested fit is SUPERSEDED for scoring.

Scoring rules (older job-keyed design, SUPERSEDED where it mentions answer_points):
- `calculated_score` = percent of scored questions (YES_NO and MULTIPLE_CHOICE) whose chosen answer has no FAIL row for the job applied to (PROPOSED 2026-10-15, NOT implemented). OPEN_ENDED is excluded from the divisor. The form's `pass_threshold` and `pooling_threshold` (see `forms`) decide the status.
- `is_hard_requirement`: if the chosen answer has a FAIL row for the job applied to, the application gets `has_hard_fail_flag` and status FAILED.
- Suggested fit (PROPOSED 2026-10-15, replaces the brand-level fit, NOT implemented): at submit, the same answers are scored once for every other job that uses the same form and has at least one `answer_points` row (a job with no rows would score 100 and always look like a better fit, so it is not compared). If another job scores higher than the job applied to AND the answers hit no hard fail for that job (a hard-requirement question whose chosen answer has a FAIL row for that job; decided 2026-10-15, hard-requirement questions are non-negotiable), one `application_fits` row is stored for it. A job the applicant hard-fails is never stored or shown as a fit. The flag only informs the admin, for example 76/100 on Store Supervisor and 80/100 on Operations Manager, and never changes the score or status. Fit rows are computed once at submit and read from storage afterwards, never rescored in list views. Only jobs on the applicant's own form are compared, because the applicant answered only that form's questions.
- Required answers (PROPOSED 2026-10-14, target behaviour, NOT what the code does today): a question with `is_required` true must be answered to submit, and the API rejects a missing or blank required answer. An unanswered optional scored question is excluded from the divisor. The older claim that every scored question is always required was never enforced by the code.
- Migration note (UNVERIFIED): existing rows have `job_id` and `expected_answer`. A migration must create a form per existing job, move its questions, convert each `expected_answer` into FAIL rows on the non-expected choices, and only then drop the old columns. Dropping them is destructive and needs your explicit confirmation.

## 3. Applications & Answers

**`applications`**
- `id` (UUID, Primary Key)
- `applicant_id` (UUID, Foreign Key -> applicants.id, Indexed)
- `job_id` (UUID, Foreign Key -> jobs.id, Indexed)
- `terms_version` (String) - e.g., "v1.0" (RA 10173 consent)
- `consent_agreed` (Boolean) - Must be true
- `resume_path` (String) - Local filesystem path
- `resume_filename` (String) - Original filename
- `resume_size_bytes` (Integer)
- `parsed_data` (JSONB) - Text/skills extracted asynchronously from PDF
- `calculated_score` (Integer) - Computed percentage (e.g., 78), over scored questions only
- `brand_points` (JSONB, nullable) - RETIRED 2026-10-15: job-level fit (see `application_fits`) replaces brand-level fit. If the column exists in the live DB it is unused; it is not dropped without your explicit confirmation (UNVERIFIED whether it exists).
- `has_hard_fail_flag` (Boolean) - True if any hard requirement was missed
- `status` (String, Indexed) - e.g., "NEW", "POOLING", "PASSED", "FAILED", "ENDORSED", "HIRED". Since 2026-10-19 the capture-first apply writes every new application as "NEW" (score NULL, no hard-fail flag) and increments `status_counts` (job, "NEW"). The dashboard cards and tally have no NEW column yet.
- `is_manual_override` (Boolean) - True if status was changed by admin
- `overridden_by_id` (UUID, nullable)
- `overridden_at` (Timestamp, nullable)
- `created_at` (Timestamp, Indexed)

**`answers`**
- `id` (UUID, Primary Key)
- `application_id` (UUID, Foreign Key -> applications.id)
- `job_question_id` (UUID, Foreign Key -> job_questions.id)
- `applicant_answer` (String)
- `is_passed` (Boolean, nullable) - STALE definition, never implemented by any code: True when the chosen answer has no FAIL row in answer_points (YES_NO and MULTIPLE_CHOICE); NULL for OPEN_ENDED (not scored). For OPEN_ENDED, `applicant_answer` holds the applicant's full text. Migration 012 (applied 2026-10-19) dropped NOT NULL on the live column and `Answer.is_passed` is `nullable=True` in the model; the capture-first apply stores NULL for every answer and nothing writes the column since. The admin detail endpoint no longer reads it: `answers[].is_passed` there is computed on read from `job_questions.correct_answer` (docs/API_CONTRACT.md, 2026-11-26).

**`application_fits`** (PROPOSED 2026-10-15, not migrated yet, migration number TO BE RENUMBERED by Structure: 011 and 012 are taken; job-level suggested fit)
- `application_id` (UUID, Foreign Key -> applications.id, Not Null)
- `job_id` (UUID, Foreign Key -> jobs.id, Not Null) - another job on the same form that the same answers score higher on than the job applied to
- `score` (Integer, Not Null) - percent for that job, same rule as `calculated_score`
- *Primary Key:* `(application_id, job_id)`. Written once at submit and never recomputed. Read by the applicant detail page (and the job cards once wired).

## 4. Aggregation (Live Tally)

**`candidates`** (migration 030, written 2026-11-24; applied to the live DB and verified 2026-11-24 (`\d candidates`)). An applicant moved to the hiring pipeline from the Applicants page; one row per application.
- `id` (UUID, Primary Key, database default)
- `application_id` (UUID, Foreign Key -> applications.id, Not Null, UNIQUE, ON DELETE CASCADE) - the unique key makes "move to candidate" safe to repeat (DECIDED 2026-11-24, recommendation).
- `stage` (String, Not Null, default `initial_interview`, Indexed) - CHECK `ck_candidates_stage`, one of: `initial_interview`, `qualifiers_exam`, `final_interview`, `requirements`, `background_check`, `onboarding`, `onboarded`. Board order is the order listed.
- `assigned_to_id` (UUID, Foreign Key -> users.id, nullable, ON DELETE SET NULL, Indexed) - the HR user handling this candidate; NULL = unassigned.
- `moved_by_id` (UUID, Foreign Key -> users.id, nullable, ON DELETE SET NULL) - who pressed Move to Candidate.
- `moved_at` (Timestamp with time zone, Not Null, default now(), Indexed) - shown as "Moved to Candidates".
- `stage_changed_at` (Timestamp with time zone, Not Null, default now()).
- Moving an applicant does NOT change `applications.status` (DECIDED 2026-11-24, recommendation).

**`status_counts`** (Incrementally updated per Rule 13.3, avoids COUNT(*) table scans)
- `job_id` (UUID, Foreign Key -> jobs.id)
- `status` (String)
- `count` (Integer)
- *Primary Key:* `(job_id, status)`

## 5. Mandatory Indexes (Rule 13.1)
- `idx_app_job_id` ON applications (job_id)
- `idx_app_status` ON applications (status)
- `idx_app_applicant_id` ON applications (applicant_id)
- `idx_app_created_at` ON applications (created_at)
- `idx_applicant_email` ON applicants (email)
- `idx_jq_form_order` ON job_questions (form_id, display_order)
- `idx_jobs_form_id` ON jobs (form_id)
- `idx_jobs_brand_created` ON jobs (brand_id, created_at DESC NULLS LAST, id) - serves GET /api/v1/admin/brands/{brand_id}/jobs (migration 006, applied 2026-10-14)
- `idx_jobs_title_trgm` ON jobs USING gin (title gin_trgm_ops) - typo-tolerant title search for GET /api/v1/admin/brands/{brand_id}/jobs `q` (migration 007, applied 2026-10-14; also installs extension `pg_trgm` 1.6)
- `idx_forms_archived_at` ON forms (archived_at)
- `idx_brands_archived_at` ON brands (archived_at) - brand archive filter (migration 013, applied 2026-10-21)
- `idx_brands_business_unit_id` ON brands (business_unit_id) - brands of one business unit (migration 017, applied 2026-11-04)
- `ux_brands_unit_slug` UNIQUE ON brands (business_unit_id, slug) - per-unit slug rule (migration 020, applied 2026-11-08; replaces the dropped `ix_brands_slug`)
- `ux_brands_unit_lower_name` UNIQUE ON brands (business_unit_id, lower(name)) - per-unit case-insensitive name rule (migration 020, applied 2026-11-08)
- `idx_business_units_archived_at` ON business_units (archived_at) - business unit archive filter (migration 017, applied 2026-11-04)
- `ix_business_units_slug` UNIQUE ON business_units (slug) - slug uniqueness (migration 017, applied 2026-11-04)
- `idx_answer_points_question_id` ON answer_points (question_id)
- `uq_answer_points_q_answer_job` UNIQUE ON answer_points (question_id, answer_value, job_id) - PROPOSED 2026-10-15 (migration 010)
- `idx_answers_application_id` ON answers (application_id)

## 6. Authentication
Columns below are verified against `app/models.py` (lines 140-165) on 2026-10-30; tables created by migrations 014 and 015. This section was missing from SCHEMA.md until now (the 2026-10-30 handover said it had been added with commit 8bc32cb, but that commit did not touch this file).

**users**
- `id` UUID, primary key
- `email` string, NOT NULL, unique (`idx_users_email`)
- `password_hash` string, NOT NULL (bcrypt via passlib, never returned by any endpoint)
- `role` string, NOT NULL; free text in the DB (no CHECK constraint). CORRECTED 2026-11-05: the SUPERADMIN, MANAGER or RECRUITER list is checked only by `VALID_ROLES` in `seed_admin.py` (line 15); no code under `app/` validates or enforces `role`. DECIDED 2026-11-05 (user): the three roles stay as the fixed set.
- `is_active` boolean, NOT NULL, default true
- `created_at` timestamptz
- `last_login_at` timestamptz, nullable
- `full_name` string, nullable, trimmed, max 100 characters. APPLIED and VERIFIED LIVE 2026-10-30 (migration 016: `character varying(100)`, nullable; the users table had 1 row, 0 names), and added to the `User` model in `app/models.py`. Shown on the profile card; null means the card shows no name. Existing SUPERADMIN row to be filled with one confirmed UPDATE after the migration.
- `first_name` string(100), nullable, trimmed. DECIDED 2026-11-05 (user, option A), APPLIED and VERIFIED LIVE (migration 018, 2026-11-05). The Users page shows First name and Last name as separate columns. `full_name` is kept for now (the profile card reads it); dropping it later is a separate, destructive step that needs explicit confirmation. The 100-character limit mirrors `full_name` (confirmed by the user's approval of migration 018).
- `last_name` string(100), nullable, trimmed. Same rules and status as `first_name`.
- `archived_at` timestamptz, nullable. DECIDED 2026-11-05 (user, option B), APPLIED and VERIFIED LIVE (migration 018, 2026-11-05). NULL = active; set = archived. Archiving sets `archived_at` and also sets `is_active = false`, so login is blocked the same way as today. Drives the Users page Archived tab. Index: none (decided 2026-11-05: staff table, far below a few hundred rows; revisit if the Users tab needs one).
- `added_by_user_id` UUID, nullable, FK to `users.id`. DECIDED 2026-11-05 (user, option A), APPLIED and VERIFIED LIVE (migration 018, 2026-11-05). The user who created this account; the Users page shows that user's name in "Added by". Existing rows, including the seeded SUPERADMIN, stay NULL and show a dash. Users are archived, never hard-deleted, so the foreign key does not block anything in normal use.
- `must_change_password` boolean, NOT NULL, default false. DECIDED 2026-11-05 (user, option B for first password), APPLIED and VERIFIED LIVE (migration 018, 2026-11-05). New users created with a generated temporary password get true; the user must change it at first login. Existing rows stay false (default false confirmed by the user's approval of migration 018). A change-password endpoint is a separate later step.

**sessions**
- `id` string, primary key (the session token, `secrets.token_urlsafe(32)`)
- `user_id` UUID, NOT NULL, FK to `users.id`
- `created_at` timestamptz
- `expires_at` timestamptz, NOT NULL (fixed 8-hour hard cap from login, never extended)
- `last_active_at` timestamptz (for the planned 10-minute idle timeout, not enforced yet)

**jobs.assignee_user_id** (DECIDED 2026-11-05 (user), APPLIED and VERIFIED LIVE (migration 018, 2026-11-05), in the `Job` model; REPLACES the earlier many-to-many `job_assignments` design, which is dropped)
- `assignee_user_id` UUID, nullable, FK to `users.id` on the existing `jobs` table. NULL = unassigned, which is every existing job. One assignee per job (user decision). The same user can be the assignee on many jobs under many brands (user decision).
- Purpose: a RECRUITER sees only the jobs assigned to them, and the applicants and resumes on those jobs. A brand shows for a RECRUITER only if at least one of its jobs is assigned to them (assumption from the user's plan, not yet confirmed).
- Who may assign: SUPERADMIN and MANAGER, on ANY job (user, option A; no creator column on `jobs`). The assignee can be a RECRUITER or a MANAGER (user).
- Audit trail: none. The `assigned_at` and `assigned_by_user_id` columns of the dropped table are not carried over (assumption, not yet confirmed).
- Index: `idx_jobs_assignee_user_id` on `jobs (assignee_user_id)`, APPLIED and VERIFIED LIVE (migration 018, 2026-11-05; rule 18.1: recruiter filtering uses it in a WHERE).
- Visibility: DECIDED 2026-11-05 (user, option A). SUPERADMIN and MANAGER see all brands and jobs; being an assignee only marks the job as theirs to work. Only RECRUITER is filtered to assigned jobs. SUPERADMIN is NOT selectable as an assignee (user, option A, 2026-11-05): assignees are MANAGER or RECRUITER only, enforced by the API when setting the assignee.
- Per-recruiter live tally: PROPOSED, NOT designed. `status_counts` is per job (SCHEMA.md section 4), so a recruiter's tally would sum the rows of their assigned jobs. It stays a counter, never a recount of applications (rule 18.3).

## 7. MRF (Manpower Request Form) -- PARTLY APPLIED (mrf_users, mrf_sessions, mrf_forms, mrf_form_questions); rest PROPOSED

Status: PARTLY APPLIED (section first PROPOSED 2026-11-10, updated 2026-11-12). `mrf_users` and `mrf_sessions` APPLIED and VERIFIED by read-back 2026-11-10 (migration 021, migrations/021_create_mrf_users_sessions.sql; 16 columns, indexes idx_mrf_users_email unique, idx_mrf_users_status, idx_mrf_sessions_user_id, idx_mrf_sessions_expires_at). All other mrf_* tables below are still PROPOSED, no migration written, except mrf_forms and mrf_form_questions: migration 022 (migrations/022_create_mrf_forms_questions.sql) APPLIED and VERIFIED by read-back 2026-11-12 (part 42); mrf_requests and mrf_request_answers APPLIED and VERIFIED by read-back 2026-11-17 (migration 024, migrations/024_create_mrf_requests_answers.sql, part 66). Migration 025 (FILE_UPLOAD answer columns) and migration 026 (mrf_form_questions.description) are APPLIED, and migration 027 (migrations/027_mrf_requests_form_id_index.sql, index idx_mrf_requests_form_id on mrf_requests(form_id), APPLIED and VERIFIED by read-back 2026-11-23) is APPLIED. Next migration number: 028.

**Confirmed (user, 2026-11-10):** MRF is a separate service with its own users, sessions, forms and requests. Option A: separate `mrf_*` tables; nothing reuses `users`, `sessions`, `forms` or `job_questions`. No business unit, brand or job link. Scoring: DECIDED none (user, 2026-11-12, part 42): MRF forms have no answer_points, no correct_answer and no hard requirement.

**Proposed, not confirmed:** the table definitions below, except mrf_forms and mrf_form_questions (DECIDED 2026-11-12, part 42; see their entries).

### mrf_users
- id UUID PK (uuid4), created_at timestamptz
- email String NOT NULL, stored lowercase, UNIQUE index. Domain allow-list enforced server-side.
- password_hash String NOT NULL (bcrypt)
- first_name, last_name String(100) NOT NULL (confirmed by the sign-up wireframe, uploaded by the user 2026-11-10: First name, Last name, Email, Password, Department, Position)
- position String NOT NULL (Head, OIC, Manager), department String NOT NULL (see lists below)
- status String NOT NULL, default 'pending' (pending, approved). Rejected or disabled: not answered, not built.
- approved_at timestamptz NULL, approved_by_user_id UUID NULL FK users.id (admin who approved)

### mrf_sessions
- Same columns as `sessions` (id String token, user_id, created_at, expires_at, last_active_at), but user_id FK mrf_users.id.
- Index on expires_at. Cookie name: `mrf_session_id` (admin cookie `session_id` is never accepted by the portal, and the reverse).

### mrf_forms
DECIDED 2026-11-12 (user, part 42, contract approved). Migration 022 APPLIED and VERIFIED by read-back 2026-11-12 (indexes idx_mrf_forms_status and idx_mrf_forms_name_lower, unique on lower(name)); model MrfForm in app/models.py. The proposal that was here before is replaced.
- id UUID PK, name String NOT NULL, status String NOT NULL default 'DRAFT' (ACTIVE, DRAFT), created_at timestamptz
- name: trimmed, required, at most 100 characters (decided, option A; 422 above that). Duplicate names are refused case-insensitively (409). Enforced by the unique index idx_mrf_forms_name_lower on lower(name) (APPLIED); the endpoint also checks first and returns 409 (built with the endpoint).
- Index on status (rule 18.1). No slug and no archived_at: status covers it, and there is no delete or archive endpoint for forms. Not tied to a business unit, brand or job.
- New forms start DRAFT. The portal lists ACTIVE forms only. ACTIVE on a form with no questions is refused (422).
- assignment (part 59, APPLIED and VERIFIED by read-back 2026-11-14, migration 023 migrations/023_mrf_forms_assignment.sql; call site BUILT and VERIFIED LIVE, part 60): VARCHAR NULL with a CHECK ck_mrf_forms_assignment against Store Operations, Head Office, Commissary, Cali Beach (exact case; a separate MRF-only list, not business_units). Null until set; set later from the form header with PATCH; cannot be cleared once set; required before ACTIVE (checked after the at-least-one-question rule). No index (not filtered or sorted on).
- archived_at timestamptz, nullable (migration 045, APPLIED 2026-12-27): set when a form is archived, NULL otherwise. An archived form is always DRAFT and its name stays reserved.

### mrf_form_questions
DECIDED 2026-11-12 (user, part 42). Same question shape as the job forms; the earlier lowercase type names and plain-list options are replaced. Migration 022 APPLIED and VERIFIED by read-back 2026-11-12; model MrfFormQuestion in app/models.py. question_text is VARCHAR NOT NULL, matching job_questions (decided 2026-11-12, option A). Indexes: idx_mrf_form_questions_form_id and the partial unique idx_mrf_form_questions_one_classification. `description` added by migration 026 (migrations/026_mrf_form_questions_description.sql), APPLIED and VERIFIED by read-back 2026-11-23 (column present, nullable, 16 existing rows null); model updated in app/models.py.
- id UUID PK, form_id FK mrf_forms.id (indexed), question_type String (YES_NO, MULTIPLE_CHOICE, OPEN_ENDED, FILE_UPLOAD; immutable after create), question_text, options JSONB nullable, is_required Boolean NOT NULL, is_classification Boolean NOT NULL default false, display_order Integer NOT NULL, description String (VARCHAR) NULL
- description: optional text shown under the question title, on every question type (DECIDED 2026-11-23, docs/API_CONTRACT.md "Question description"). Stored stripped; NULL when none, never an empty string (a blank value is stored as NULL). At most 500 characters, enforced in the application, not by the database. No index. It is not an answer: mrf_request_answers is unchanged.
- options: as in the job forms. MULTIPLE_CHOICE is a list of {"id","text"} with server-assigned ids and 3 or more entries; YES_NO has an optional pair of labels; OPEN_ENDED has none.
- is_required: set in the builder; default on for YES_NO and MULTIPLE_CHOICE, off for OPEN_ENDED.
- No scoring columns (no answer_points, correct_answer or hard requirement).
- Partial unique index on form_id where is_classification: at most one classification question per form (the API returns 409 on a second).
- allow_multiple Boolean NOT NULL default false (migration 044, APPLIED 2026-12-27): a MULTIPLE_CHOICE question accepts more than one choice. The answer is stored in mrf_request_answers.answer as the chosen labels, one per line, in the question's option order.
- is_position Boolean NOT NULL default false (migration 042, APPLIED 2026-12-26): the locked Job Position Title question. Partial unique index on form_id where is_position. The migration marks the existing `Job Position Title` question, and adds one as first to every form without it.
- Classification question: MULTIPLE_CHOICE, required, options exactly Rank and File, Supervisory, Managerial from one constant in app/mrf_lists.py; its options and flag are locked.
- A question that has answers cannot be deleted (409). That check is IMPLEMENTED (part 66, 2026-11-17): the foreign key mrf_request_answers.question_id (no ON DELETE) blocks the delete and the handler returns 409, see docs/API_CONTRACT.md.

### mrf_requests
DECIDED 2026-12-26 (user): recruiters take part in MRF intake. They view requests and move For review to On Going; closing, cancelling, reopening and the credited recruiter stay with SUPERADMIN and MANAGER. Supersedes the 2026-11-17 decision where they differ.
APPLIED 2026-12-26 with the user's confirmation, read back OK (migration 041): status gains FOR REVIEW MRF and it becomes the default; new column headcount INTEGER NULL, CHECK 1 to 999. Existing rows are unchanged.
DECIDED 2026-11-17 (user, part 64). APPLIED and VERIFIED by read-back 2026-11-17 (migration 024, migrations/024_create_mrf_requests_answers.sql, 0 rows). department is NULLABLE (user, part 66, option A).
- id UUID PK, form_id FK mrf_forms.id, user_id FK mrf_users.id, created_at timestamptz
- classification String NOT NULL (copied from the classification answer at submit)
- department String (copied from the submitter at submit)
- assignment String NOT NULL (copied from the form at submit)
- status String NOT NULL default 'ON GOING MRF'. Values ON GOING MRF, PARTIALLY CLOSED MRF, CLOSED MRF, CANCELLED MRF (CHANGED 2026-11-27, migration 031; the list MRF_REQUEST_STATUSES and the allowed-change map MRF_REQUEST_STATUS_TRANSITIONS are in app/mrf_lists.py, the CHECK is ck_mrf_requests_status in the DB). CLOSED MRF and CANCELLED MRF are final.
- remarks Text NULL (trimmed, max 500, DECIDED 2026-11-17, part 65 sign-off (a); constant MRF_REMARKS_MAX_LENGTH). Required on CANCELLED MRF, optional otherwise (CHANGED 2026-11-27).
- decided_by_user_id UUID NULL FK users.id; decided_at timestamptz NULL (both NULL until the first status change; since 2026-11-27 they record the LATEST status change, there is no history table)
- closed_at timestamptz NULL (ADDED 2026-11-27, migration 031; set only when the status becomes CLOSED MRF; used by the recruiter metrics date filter)
- Indexes (rule 18.1): status, classification, department, created_at, user_id, form_id (migration 027, used by the MRF form delete check), closed_at (idx_mrf_requests_closed_at, migration 031)
- Migration 031 APPLIED 2026-11-27 with the user's explicit confirmation naming the loss (Pending and Approved merged to ON GOING MRF, so that distinction is lost; 5 rows; Rejected renamed to CANCELLED MRF, 3 rows, remarks kept); read back OK; backup table mrf_requests_bak_20261127 (8 rows, plain copy, no indexes; delete only on the user's confirmation). Code commit 45f55ba.
- recruiter_user_id UUID NULL FK users.id ON DELETE SET NULL (ADDED 2026-11-27, migration 032; the recruiter credited for the MRF, NULL means Unassigned and scores nobody; set through PATCH /api/v1/admin/mrf/requests/{request_id}/recruiter; only an active, non-archived RECRUITER can be chosen). Index idx_mrf_requests_recruiter_user_id (rule 18.1, used by the Recruiters metrics page).
- Migration 032 (migrations/032_mrf_requests_recruiter.sql) APPLIED 2026-11-27 with the user's explicit confirmation; additive, no data lost; read back OK (column, index, FK ON DELETE SET NULL); 11 rows at the time, all NULL. Code commits d4f2e0f (backend) and 722478f (review modal Recruiter select).

### mrf_request_answers
APPLIED and VERIFIED by read-back 2026-11-17 (migration 024, 0 rows). answer is NOT NULL (user, part 66, option A).
- id UUID PK, request_id FK mrf_requests.id (covered by the unique index below), question_id FK mrf_form_questions.id (indexed), answer Text
- `answer_file_path` (String, nullable), `answer_file_name` (String, nullable), `answer_file_size` (Integer, nullable) - PROPOSED 2026-11-23, migration 025 not yet written: set only for a `FILE_UPLOAD` answer (the uploaded PDF's saved path, original filename and byte size, mirroring `Application.resume_path` / `resume_filename` / `resume_size_bytes`); `answer` stays NULL on a `FILE_UPLOAD` row. Storage root: new env var `MRF_ATTACHMENT_STORAGE_PATH`, default `/data/mrf_attachments`, separate from `/data/resumes`. On-disk filename `{request_id}_{question_id}.pdf`. Validation: `content_type == application/pdf` plus a `%PDF` magic-byte check, same as the resume upload; proposed 10 MB cap, 422 over it.
- answer stores the label text for YES_NO and MULTIPLE_CHOICE (single answer),
  the typed text for OPEN_ENDED, trimmed, at most 1000 characters (DECIDED 2026-11-17, part 65 sign-off (b); constant MRF_ANSWER_MAX_LENGTH).
- Unique (request_id, question_id) (DECIDED 2026-11-17, part 65 sign-off (g), option A). Its leading column
  request_id serves the admin get-one lookup, so there is no separate request_id index.
- Index on question_id (DECIDED, part 65 sign-off (g), option A, rule 18.1): serves the answered-question
  DELETE 409 check.

### mrf_recruiter_points
ADDED 2026-11-27 (migration 033, migrations/033_mrf_recruiter_points.sql, APPLIED and VERIFIED by read-back with the user's explicit confirmation; additive; code commit 68bfe9f). The points a closed MRF earns per assignment and classification, used by the Recruiters metrics page (feature F2; scores are computed live from this table, so editing points rescores past closed MRFs).
- assignment VARCHAR NOT NULL, classification VARCHAR NOT NULL; primary key (assignment, classification) named pk_mrf_recruiter_points (no extra index, 12 rows)
- points INTEGER NOT NULL, CHECK 0 to 100 (ck_mrf_recruiter_points_points; keep in step with MRF_RECRUITER_POINTS_MAX in app/routers/admin_metrics.py)
- updated_at timestamptz NOT NULL default now(); updated_by_user_id UUID NULL FK users.id ON DELETE SET NULL (a PUT stamps both on every row)
- No CHECK on the two key columns: the code validates them against MRF_ASSIGNMENTS and MRF_CLASSIFICATION_OPTIONS (app/mrf_lists.py), so a new assignment needs only new rows.
- Seed (the mockup's numbers, NOT confirmed by the user, editable through PUT /api/v1/admin/metrics/recruiter-points): Head Office, Commissary and Cali Beach: Managerial 5, Supervisory 3, Rank and File 2; Store Operations: Managerial 3, Supervisory 2, Rank and File 1. A pair with no row scores 0 (the live ZZ del test throwaway values have no row).

### Fixed lists (confirmed by user; one documented constant, app/mrf_lists.py, validated server-side)
- Position: Head, OIC, Manager
- Department: Accounting, Admin, Audit, BCC, Executive, Human Resources, Marketing, Operations, Procurement, Project Management, Research and Development, Sales, Repairs and Maintenance
- Allowed email domains: bigtimeempire.com, thesandwichguy.com, paresretiro.com, nutraprimecorp.com, sapporomilktea.com

### Open (not answered, not built)
- Answered 2026-11-10 (part 28, recorded in docs/API_CONTRACT.md): SUPERADMIN and MANAGER approve MRF accounts; the sidebar MRF item and the Users tab carry a badge that counts pending accounts only; the Users tab pending group is contracted (PROPOSED, not built).
- DECIDED 2026-11-17 (user, part 64): SUPERADMIN and MANAGER change request status (they count as HR for MRF) through POST /api/v1/admin/mrf/requests/{request_id}/decision (REPLACED 2026-11-27 by PATCH /api/v1/admin/mrf/requests/{request_id}/status with four statuses, see the mrf_requests section; the rule that follows is the original and is history); transitions are Pending to Approved or Rejected, once, final; the Assignment column is mrf_requests.assignment, copied from the form at submit.
- Still open: admin-created accounts pre-approved or not.

## Migration 034: MRF Google sign-in (APPLIED 2026-12-23, confirmed with \d mrf_users)
- `mrf_users.password_hash`: NOT NULL dropped. Column and data kept.
- `mrf_users.google_sub`: new, String, nullable, unique index `idx_mrf_users_google_sub`.

## candidate_events (migration 035)
Candidate activity history; the app only adds rows. Migration 039 (APPLIED 2026-12-26) adds `note_body` (VARCHAR(2000), null), the earlier or deleted note text, and the `event_type` values `note_edited` and `note_deleted`. Columns: `id`, `application_id` (FK applications, cascade delete), `actor_id` (FK users, set null), `event_type` (`moved_to_candidates`, `stage_changed`, `moved_back`, `locked`, `unlocked`), `from_stage`, `to_stage`, `created_at`. Index: (`application_id`, `created_at` DESC). Tied to the application so history survives moving back.

## candidates: lock columns (migration 036)
`locked_at` (TIMESTAMPTZ, null = not locked) and `locked_by_id` (FK users, set null). `locked_at` alone decides whether a candidate is locked.

## candidate_tags (migration 037)
APPLIED 2026-12-26, confirmed with \d candidate_tags. Columns: `id`, `application_id` (FK applications, cascade delete), `name` (VARCHAR(30), not null, not blank), `created_by_id` (FK users, nullable, set null), `created_at`. Unique index `uq_candidate_tags_app_name` on (`application_id`, `lower(name)`): no case-insensitive duplicates, and it also serves lookups by `application_id`. Tied to the application so tags survive moving back.

## candidate_notes (migration 038)
APPLIED 2026-12-26, confirmed with \d candidate_notes. Columns: `id`, `application_id` (FK applications, cascade delete), `body` (VARCHAR(2000), not null, not blank), `created_by_id` (FK users, nullable, set null), `created_at`. Index `idx_candidate_notes_app_created` on (`application_id`, `created_at` DESC). Tied to the application so notes survive moving back. Migration 039 (APPLIED 2026-12-26) adds `edited_at` (TIMESTAMPTZ, null = never edited). The author or a SUPERADMIN may edit a note or delete it; delete removes the row.

## hiring_settings (migration 040; APPLIED and verified 2026-12-26)

Company-wide hiring settings. Exactly one row.

| Column | Type | Rules |
|---|---|---|
| id | SMALLINT | primary key, always 1 (CHECK) |
| stalled_days | INTEGER | NOT NULL, default 7, CHECK 1 to 90 |
| updated_at | TIMESTAMPTZ | NOT NULL, default now() |
| updated_by_id | UUID | nullable, references users(id), ON DELETE SET NULL |

The same migration adds an index on `candidates(stage_changed_at)`.

## jobs: MRF link (migration 043, APPLIED 2026-12-26)
- jobs.mrf_request_id UUID NULL, FK mrf_requests.id ON DELETE SET NULL, indexed (idx_jobs_mrf_request_id).

### mrf_form_questions.section (migration 046, APPLIED 2026-12-27)

- section String NOT NULL default 'OTHER', CHECK in: SUMMARY, REASON, COMPENSATION, JOB, REMARKS, OTHER.
- Says where the answer appears on the exported MRF form. It is read live, so it also applies to requests already submitted.

## Candidate stage checklist (migration 047, APPLIED 2026-12-28)

One shared checklist per stage for all positions (DECIDED 2026-12-28, user). Stage values are the same as `candidates.stage`.

### candidate_checklist_items
- `id` UUID primary key
- `stage` String NOT NULL, CHECK in the `candidates.stage` values
- `label` VARCHAR(120) NOT NULL, not blank
- `position` INTEGER NOT NULL, order within the stage
- `is_active` BOOLEAN NOT NULL default true (hide items, do not delete them)

### candidate_checklist_ticks
- `application_id` FK applications, cascade delete
- `item_id` FK candidate_checklist_items, restrict delete
- `ticked_by_id` FK users, nullable, set null
- `ticked_at` TIMESTAMPTZ NOT NULL default now()
- Primary key (`application_id`, `item_id`). Unticking deletes the row.

### candidate_stage_files
- `id` UUID primary key
- `application_id` FK applications, cascade delete
- `stage` String NOT NULL, same CHECK
- `file_path` String NOT NULL, under RESUME_STORAGE_PATH/stage-files, server-generated name
- `original_name` VARCHAR(255) NOT NULL
- `uploaded_by_id` FK users, nullable, set null
- `uploaded_at` TIMESTAMPTZ NOT NULL default now()
- Index on (`application_id`, `stage`)

### candidate_notes
- Add `stage` String NULL, same CHECK. NULL = a general note.

### candidate_events
- New `event_type` values: `checklist_ticked`, `checklist_unticked`, `file_added`, `file_removed`.

### Rules (enforced by the server)
- Moving to a later stage needs every active item of the current stage ticked.
- A locked candidate accepts no tick or file changes.
- Stage files: PDF, JPG or PNG, 5 MB maximum, signed-in users only.

## candidate_offers (migration 048; CONTRACTED 2026-12-28, user; APPLIED 2026-12-28)
- `application_id` UUID PRIMARY KEY, references `applications(id)` ON DELETE CASCADE (one offer per application; kept when a candidate is moved back).
- `position_title` VARCHAR(150), `basic_salary` VARCHAR(100), `other_compensations` VARCHAR(1000), `remarks` VARCHAR(2000): all nullable text.
- `work_arrangement` VARCHAR(10) nullable, CHECK in (`ONSITE`, `HYBRID`, `REMOTE`).
- `start_date` DATE nullable.
- `status` VARCHAR(10) NOT NULL DEFAULT `NOT_SENT`, CHECK in (`NOT_SENT`, `SENT`, `ACCEPTED`, `DECLINED`).
- `updated_by_user_id` UUID nullable, references `users(id)` ON DELETE SET NULL.
- `updated_at` TIMESTAMPTZ NOT NULL DEFAULT now().
- No extra index: rows are read by primary key only.

## candidate_offer_history (migration 049; CONTRACTED 2026-12-28, user; APPLIED 2026-12-28)
- `id` UUID PRIMARY KEY DEFAULT gen_random_uuid().
- `application_id` UUID NOT NULL, references `applications(id)` ON DELETE CASCADE.
- `actor_user_id` UUID nullable, references `users(id)` ON DELETE SET NULL.
- `changes` JSONB NOT NULL: list of `{field, old, new}`.
- `created_at` TIMESTAMPTZ NOT NULL DEFAULT now().
- Index on (`application_id`, `created_at` DESC).
