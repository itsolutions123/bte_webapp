import uuid
from datetime import datetime, timezone, timedelta
from sqlalchemy import Column, String, Text, Integer, Boolean, ForeignKey, DateTime, Date, Index, func
from sqlalchemy.dialects.postgresql import UUID, JSONB
from sqlalchemy.orm import relationship
from .database import Base
from .mrf_lists import (
    MRF_FORM_NAME_MAX_LENGTH,
    MRF_FORM_STATUS_DRAFT,
    MRF_REQUEST_STATUS_FOR_REVIEW,
)

def utc_now():
    return datetime.now(timezone.utc)

class BusinessUnit(Base):
    __tablename__ = "business_units"
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    slug = Column(String, unique=True, index=True, nullable=False)
    name = Column(String, nullable=False)
    archived_at = Column(DateTime(timezone=True), nullable=True)

class Brand(Base):
    __tablename__ = "brands"
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    slug = Column(String, index=True, nullable=False)
    name = Column(String, nullable=False)
    archived_at = Column(DateTime(timezone=True), nullable=True)
    business_unit_id = Column(UUID(as_uuid=True), ForeignKey("business_units.id"), nullable=True)
    
    jobs = relationship("Job", back_populates="brand")

class Job(Base):
    __tablename__ = "jobs"
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    brand_id = Column(UUID(as_uuid=True), ForeignKey("brands.id"), nullable=False)
    slug = Column(String, index=True, nullable=False)
    title = Column(String, nullable=False)
    description = Column(Text, nullable=True)
    requirements = Column(Text, nullable=True)
    pass_threshold = Column(Integer, nullable=True)
    pooling_threshold = Column(Integer, nullable=True)
    is_active = Column(Boolean, default=True)
    created_at = Column(DateTime(timezone=True), default=utc_now)
    form_id = Column(UUID(as_uuid=True), ForeignKey("forms.id"), nullable=True)
    expires_at = Column(DateTime(timezone=True), nullable=True)  # expiry disabled 2026-11-24 (migration 029): kept, never written
    archived_at = Column(DateTime(timezone=True), nullable=True)
    location = Column(String, nullable=True)
    pay_information = Column(String, nullable=True)
    job_type = Column(String, nullable=True)
    employee_classification = Column(String, nullable=True)
    assignee_user_id = Column(UUID(as_uuid=True), ForeignKey("users.id"), nullable=True, index=True)

    mrf_request_id = Column(UUID(as_uuid=True), ForeignKey("mrf_requests.id", ondelete="SET NULL"), nullable=True)  # migration 043

    __table_args__ = (Index("idx_jobs_mrf_request_id", "mrf_request_id"),)

    brand = relationship("Brand", back_populates="jobs")
    questions = relationship("JobQuestion", back_populates="job")
    applications = relationship("Application", back_populates="job")

class Form(Base):
    __tablename__ = "forms"
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    slug = Column(String, unique=True, index=True, nullable=False)
    name = Column(String, nullable=False)
    created_at = Column(DateTime(timezone=True), default=utc_now)
    archived_at = Column(DateTime(timezone=True), nullable=True)

class Applicant(Base):
    __tablename__ = "applicants"
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    first_name = Column(String, nullable=False)
    last_name = Column(String, nullable=False)
    email = Column(String, nullable=False)
    phone = Column(String, index=True, nullable=True)
    created_at = Column(DateTime(timezone=True), default=utc_now)
    address = Column(String, nullable=True)
    gender = Column(String, nullable=True)
    date_of_birth = Column(Date, nullable=True)

    applications = relationship("Application", back_populates="applicant")

    __table_args__ = (
        Index('idx_applicant_email', 'email', unique=True),
    )

class Parameter(Base):
    __tablename__ = "parameters"
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    slug = Column(String, unique=True, index=True, nullable=False)
    name = Column(String, nullable=False)
    description = Column(Text, nullable=True)
    
    job_questions = relationship("JobQuestion", back_populates="parameter")

class JobQuestion(Base):
    __tablename__ = "job_questions"
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    job_id = Column(UUID(as_uuid=True), ForeignKey("jobs.id"), nullable=True)
    parameter_id = Column(UUID(as_uuid=True), ForeignKey("parameters.id"), nullable=True)
    form_id = Column(UUID(as_uuid=True), ForeignKey("forms.id"), nullable=True)
    display_order = Column(Integer, nullable=False, default=0)
    question_type = Column(String, nullable=True)
    question_text = Column(String, nullable=False)
    options = Column(JSONB(none_as_null=True), nullable=True)
    expected_answer = Column(String, nullable=True)
    correct_answer = Column(JSONB(none_as_null=True), nullable=True)
    is_hard_requirement = Column(Boolean, default=False)

    job = relationship("Job", back_populates="questions")
    parameter = relationship("Parameter", back_populates="job_questions")

class Application(Base):
    __tablename__ = "applications"
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    applicant_id = Column(UUID(as_uuid=True), ForeignKey("applicants.id"), nullable=False)
    job_id = Column(UUID(as_uuid=True), ForeignKey("jobs.id"), nullable=False)
    terms_version = Column(String, nullable=False, default="v1.0")
    consent_agreed = Column(Boolean, nullable=False, default=True)
    resume_path = Column(String, nullable=False)
    resume_filename = Column(String, nullable=False)
    resume_size_bytes = Column(Integer, nullable=False)
    parsed_data = Column(JSONB, nullable=True)
    calculated_score = Column(Integer, nullable=True)
    has_hard_fail_flag = Column(Boolean, default=False)
    status = Column(String, nullable=False, default="NEW")
    is_manual_override = Column(Boolean, default=False)
    overridden_by_id = Column(UUID(as_uuid=True), nullable=True)
    overridden_at = Column(DateTime(timezone=True), nullable=True)
    created_at = Column(DateTime(timezone=True), default=utc_now)

    job = relationship("Job", back_populates="applications")
    applicant = relationship("Applicant", back_populates="applications")
    answers = relationship("Answer", back_populates="application")

    __table_args__ = (
        Index('idx_app_job_id', 'job_id'),
        Index('idx_app_status', 'status'),
        Index('idx_app_applicant_id', 'applicant_id'),
        Index('idx_app_created_at', 'created_at'),
    )

class Answer(Base):
    __tablename__ = "answers"
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    application_id = Column(UUID(as_uuid=True), ForeignKey("applications.id"), nullable=False)
    job_question_id = Column(UUID(as_uuid=True), ForeignKey("job_questions.id"), nullable=False)
    applicant_answer = Column(String, nullable=False)
    is_passed = Column(Boolean, nullable=True)

    application = relationship("Application", back_populates="answers")

class StatusCount(Base):
    __tablename__ = "status_counts"
    job_id = Column(UUID(as_uuid=True), ForeignKey("jobs.id"), primary_key=True)
    status = Column(String, primary_key=True)
    count = Column(Integer, default=0, nullable=False)

class Candidate(Base):
    # docs/SCHEMA.md "candidates" (migration 030). One row per application; stage is limited by a database CHECK.
    __tablename__ = "candidates"
    id = Column(UUID(as_uuid=True), primary_key=True, server_default=func.gen_random_uuid())
    application_id = Column(UUID(as_uuid=True), ForeignKey("applications.id", ondelete="CASCADE"), nullable=False, unique=True)
    stage = Column(String, nullable=False, default="initial_interview", server_default="initial_interview")
    assigned_to_id = Column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    moved_by_id = Column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    moved_at = Column(DateTime(timezone=True), nullable=False, default=utc_now, server_default=func.now())
    stage_changed_at = Column(DateTime(timezone=True), nullable=False, default=utc_now, server_default=func.now())
    locked_at = Column(DateTime(timezone=True), nullable=True)
    locked_by_id = Column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True)

class CandidateEvent(Base):
    # docs/SCHEMA.md "candidate_events" (migration 035). Rows are only added.
    __tablename__ = "candidate_events"
    id = Column(UUID(as_uuid=True), primary_key=True, server_default=func.gen_random_uuid())
    application_id = Column(UUID(as_uuid=True), ForeignKey("applications.id", ondelete="CASCADE"), nullable=False)
    actor_id = Column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    event_type = Column(String, nullable=False)
    from_stage = Column(String, nullable=True)
    to_stage = Column(String, nullable=True)
    note_body = Column(String(2000), nullable=True)
    created_at = Column(DateTime(timezone=True), nullable=False, default=utc_now, server_default=func.now())

class CandidateTag(Base):
    # docs/SCHEMA.md "candidate_tags" (migration 037). Tied to the application so tags survive moving back.
    __tablename__ = "candidate_tags"
    id = Column(UUID(as_uuid=True), primary_key=True, server_default=func.gen_random_uuid())
    application_id = Column(UUID(as_uuid=True), ForeignKey("applications.id", ondelete="CASCADE"), nullable=False)
    name = Column(String(30), nullable=False)
    created_by_id = Column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    created_at = Column(DateTime(timezone=True), nullable=False, default=utc_now, server_default=func.now())

class CandidateNote(Base):
    # docs/SCHEMA.md "candidate_notes" (migration 038). Rows are only added.
    __tablename__ = "candidate_notes"
    id = Column(UUID(as_uuid=True), primary_key=True, server_default=func.gen_random_uuid())
    application_id = Column(UUID(as_uuid=True), ForeignKey("applications.id", ondelete="CASCADE"), nullable=False)
    body = Column(String(2000), nullable=False)
    edited_at = Column(DateTime(timezone=True), nullable=True)
    stage = Column(String, nullable=True)
    created_by_id = Column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    created_at = Column(DateTime(timezone=True), nullable=False, default=utc_now, server_default=func.now())

class User(Base):
    __tablename__ = "users"
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    email = Column(String, nullable=False)
    password_hash = Column(String, nullable=False)
    role = Column(String, nullable=False)
    is_active = Column(Boolean, default=True, nullable=False)
    created_at = Column(DateTime(timezone=True), default=utc_now)
    last_login_at = Column(DateTime(timezone=True), nullable=True)
    full_name = Column(String(100), nullable=True)
    first_name = Column(String(100), nullable=True)
    last_name = Column(String(100), nullable=True)
    archived_at = Column(DateTime(timezone=True), nullable=True)
    added_by_user_id = Column(UUID(as_uuid=True), ForeignKey("users.id"), nullable=True)
    must_change_password = Column(Boolean, default=False, nullable=False)

    sessions = relationship("Session", back_populates="user")

    __table_args__ = (
        Index('idx_users_email', 'email', unique=True),
    )

class Session(Base):
    __tablename__ = "sessions"
    id = Column(String, primary_key=True)
    user_id = Column(UUID(as_uuid=True), ForeignKey("users.id"), nullable=False)
    created_at = Column(DateTime(timezone=True), default=utc_now)
    expires_at = Column(DateTime(timezone=True), nullable=False)
    last_active_at = Column(DateTime(timezone=True), default=utc_now)

    user = relationship("User", back_populates="sessions")


class MrfUser(Base):
    # MRF portal account, separate from the admin users table (migration 021, table already live).
    __tablename__ = "mrf_users"
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    first_name = Column(String(100), nullable=False)
    last_name = Column(String(100), nullable=False)
    email = Column(String, nullable=False)
    password_hash = Column(String, nullable=True)
    google_sub = Column(String, nullable=True)
    position = Column(String, nullable=False)
    department = Column(String, nullable=False)
    status = Column(String, nullable=False, default="pending", server_default="pending")
    created_at = Column(DateTime(timezone=True), nullable=False, default=utc_now)
    approved_at = Column(DateTime(timezone=True), nullable=True)
    approved_by_user_id = Column(UUID(as_uuid=True), ForeignKey("users.id"), nullable=True)

    __table_args__ = (
        Index("idx_mrf_users_email", "email", unique=True),
        Index("idx_mrf_users_google_sub", "google_sub", unique=True),
        Index("idx_mrf_users_status", "status"),
    )


class MrfSession(Base):
    # MRF portal session, separate from the admin sessions table (migration 021, table already live).
    # Fixed 8-hour hard cap in expires_at, no idle timeout (DECIDED part 37, docs/API_CONTRACT.md).
    __tablename__ = "mrf_sessions"
    id = Column(String, primary_key=True)
    user_id = Column(UUID(as_uuid=True), ForeignKey("mrf_users.id"), nullable=False)
    created_at = Column(DateTime(timezone=True), default=utc_now)
    expires_at = Column(DateTime(timezone=True), nullable=False)
    last_active_at = Column(DateTime(timezone=True), default=utc_now)

    __table_args__ = (
        Index("idx_mrf_sessions_expires_at", "expires_at"),
        Index("idx_mrf_sessions_user_id", "user_id"),
    )


class MrfForm(Base):
    # MRF form (migration 022, table already live). Separate from the job forms table; never attached to jobs.
    # Status is ACTIVE or DRAFT (app/mrf_lists.py). Duplicate names are refused case-insensitively by the unique index on lower(name).
    __tablename__ = "mrf_forms"
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    name = Column(String(MRF_FORM_NAME_MAX_LENGTH), nullable=False)
    status = Column(String, nullable=False, default=MRF_FORM_STATUS_DRAFT, server_default=MRF_FORM_STATUS_DRAFT)
    created_at = Column(DateTime(timezone=True), nullable=False, default=utc_now)
    # Migration 023. Null until set from the form header; one of MRF_ASSIGNMENTS (the database CHECK enforces it).
    assignment = Column(String, nullable=True)
    archived_at = Column(DateTime(timezone=True), nullable=True)  # migration 045

    __table_args__ = (
        Index("idx_mrf_forms_name_lower", func.lower(name), unique=True),
        Index("idx_mrf_forms_status", "status"),
    )


class MrfFormQuestion(Base):
    # MRF form question (migration 022, table already live). Same type names and option shape as job_questions, no scoring columns.
    # At most one is_classification question per form (partial unique index).
    __tablename__ = "mrf_form_questions"
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    form_id = Column(UUID(as_uuid=True), ForeignKey("mrf_forms.id"), nullable=False)
    question_type = Column(String, nullable=False)
    question_text = Column(String, nullable=False)
    options = Column(JSONB(none_as_null=True), nullable=True)
    is_required = Column(Boolean, nullable=False)
    is_classification = Column(Boolean, nullable=False, default=False, server_default="false")
    is_position = Column(Boolean, nullable=False, default=False, server_default="false")  # locked Job Position Title (migration 042)
    allow_multiple = Column(Boolean, nullable=False, default=False, server_default="false")  # migration 044
    section = Column(String, nullable=False, default="OTHER", server_default="OTHER")  # migration 046
    display_order = Column(Integer, nullable=False)
    # Optional description shown under the question title (migration 026, docs/API_CONTRACT.md "Question description"). NULL when none; never an empty string.
    description = Column(String, nullable=True)

    __table_args__ = (
        Index("idx_mrf_form_questions_form_id", "form_id"),
        Index("idx_mrf_form_questions_one_classification", "form_id", unique=True, postgresql_where=is_classification),
        Index("idx_mrf_form_questions_one_position", "form_id", unique=True, postgresql_where=is_position),
    )


class MrfRequest(Base):
    # MRF request submitted by an MRF portal user (migration 024, table already live). One row per submitted form.
    # classification and assignment are copied at submit time (DECIDED part 64). department is the submitter's department.
    # Status is one of MRF_REQUEST_STATUSES (app/mrf_lists.py); the database CHECK ck_mrf_requests_status enforces it.
    # decided_by_user_id (admin users table) and decided_at record the latest status change (migration 031, no history table).
    # closed_at is set once, only when the status becomes CLOSED MRF (a final status).
    __tablename__ = "mrf_requests"
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    form_id = Column(UUID(as_uuid=True), ForeignKey("mrf_forms.id"), nullable=False)
    user_id = Column(UUID(as_uuid=True), ForeignKey("mrf_users.id"), nullable=False)
    created_at = Column(DateTime(timezone=True), nullable=False, default=utc_now)
    classification = Column(String, nullable=False)
    department = Column(String, nullable=True)
    assignment = Column(String, nullable=False)
    status = Column(
        String,
        nullable=False,
        default=MRF_REQUEST_STATUS_FOR_REVIEW,
        server_default=MRF_REQUEST_STATUS_FOR_REVIEW,
    )
    remarks = Column(Text, nullable=True)
    decided_by_user_id = Column(UUID(as_uuid=True), ForeignKey("users.id"), nullable=True)
    decided_at = Column(DateTime(timezone=True), nullable=True)
    closed_at = Column(DateTime(timezone=True), nullable=True)
    headcount = Column(Integer, nullable=True)  # people needed (migration 041)
    # Recruiter credited for this MRF (migration 032, DECIDED 2026-11-27, nullable; NULL means Unassigned and scores nobody).
    # Set through PATCH /api/v1/admin/mrf/requests/{request_id}/recruiter; only an active, non-archived RECRUITER can be chosen.
    recruiter_user_id = Column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True)

    __table_args__ = (
        Index("idx_mrf_requests_status", "status"),
        Index("idx_mrf_requests_classification", "classification"),
        Index("idx_mrf_requests_department", "department"),
        Index("idx_mrf_requests_created_at", "created_at"),
        Index("idx_mrf_requests_user_id", "user_id"),
        Index("idx_mrf_requests_form_id", "form_id"),
        Index("idx_mrf_requests_recruiter_user_id", "recruiter_user_id"),
    )


class MrfRequestAnswer(Base):
    # One answer per answered question of an MRF request (migration 024, table already live;
    # migration 025 adds the three answer_file_* columns and makes answer nullable).
    # answer is label text (YES_NO, MULTIPLE_CHOICE) or typed text (OPEN_ENDED); unanswered questions are not stored.
    # For FILE_UPLOAD, answer stays NULL and answer_file_path/_name/_size hold the saved PDF instead.
    # Unique (request_id, question_id); no ON DELETE on the foreign keys.
    __tablename__ = "mrf_request_answers"
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    request_id = Column(UUID(as_uuid=True), ForeignKey("mrf_requests.id"), nullable=False)
    question_id = Column(UUID(as_uuid=True), ForeignKey("mrf_form_questions.id"), nullable=False)
    answer = Column(Text, nullable=True)
    answer_file_path = Column(String, nullable=True)
    answer_file_name = Column(String, nullable=True)
    answer_file_size = Column(Integer, nullable=True)

    __table_args__ = (
        Index("idx_mrf_request_answers_request_question", "request_id", "question_id", unique=True),
        Index("idx_mrf_request_answers_question_id", "question_id"),
    )


class MrfRecruiterPoints(Base):
    # Points a closed MRF earns per assignment and classification (migration 033, docs/API_CONTRACT.md recruiter-points, CONTRACTED 2026-11-27).
    # 12 rows today (assignments times classifications in app/mrf_lists.py). The key values are validated in code, not by a CHECK.
    # The points CHECK (0 to 100) is in the migration; keep it in step with MRF_RECRUITER_POINTS_MAX in app/routers/admin_metrics.py.
    __tablename__ = "mrf_recruiter_points"
    assignment = Column(String, primary_key=True)
    classification = Column(String, primary_key=True)
    points = Column(Integer, nullable=False)
    updated_at = Column(DateTime(timezone=True), nullable=False, default=utc_now)
    updated_by_user_id = Column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True)

class HiringSetting(Base):
    # docs/SCHEMA.md "hiring_settings" (migration 040). Exactly one row, id 1.
    __tablename__ = "hiring_settings"
    id = Column(Integer, primary_key=True)
    stalled_days = Column(Integer, nullable=False, default=7)
    updated_at = Column(DateTime(timezone=True), nullable=False, default=utc_now)
    updated_by_id = Column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True)


from sqlalchemy import Column, Integer, String, Boolean, DateTime, ForeignKey


class CandidateChecklistItem(Base):
    # docs/SCHEMA.md "candidate_checklist_items" (migration 047).
    __tablename__ = "candidate_checklist_items"
    id = Column(UUID(as_uuid=True), primary_key=True, server_default=func.gen_random_uuid())
    stage = Column(String, nullable=False)
    label = Column(String(120), nullable=False)
    position = Column(Integer, nullable=False)
    is_active = Column(Boolean, default=True, nullable=False)


class CandidateChecklistTick(Base):
    # docs/SCHEMA.md "candidate_checklist_ticks" (migration 047).
    __tablename__ = "candidate_checklist_ticks"
    application_id = Column(UUID(as_uuid=True), ForeignKey("applications.id", ondelete="CASCADE"), primary_key=True)
    item_id = Column(UUID(as_uuid=True), ForeignKey("candidate_checklist_items.id", ondelete="RESTRICT"), primary_key=True)
    ticked_by_id = Column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    ticked_at = Column(DateTime(timezone=True), nullable=False, default=utc_now, server_default=func.now())


from sqlalchemy import Date


class CandidateOffer(Base):
    # docs/SCHEMA.md "candidate_offers" (migration 048). One offer per application.
    __tablename__ = "candidate_offers"
    application_id = Column(UUID(as_uuid=True), ForeignKey("applications.id", ondelete="CASCADE"), primary_key=True)
    position_title = Column(String(150), nullable=True)
    basic_salary = Column(String(100), nullable=True)
    other_compensations = Column(String(1000), nullable=True)
    work_arrangement = Column(String(10), nullable=True)
    start_date = Column(Date, nullable=True)
    status = Column(String(10), nullable=False, default="NOT_SENT", server_default="NOT_SENT")
    remarks = Column(String(2000), nullable=True)
    updated_by_user_id = Column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    updated_at = Column(DateTime(timezone=True), nullable=False, default=utc_now, server_default=func.now())


class CandidateOfferHistory(Base):
    # docs/SCHEMA.md "candidate_offer_history" (migration 049).
    __tablename__ = "candidate_offer_history"
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4, server_default=func.gen_random_uuid())
    application_id = Column(UUID(as_uuid=True), ForeignKey("applications.id", ondelete="CASCADE"), nullable=False)
    actor_user_id = Column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    changes = Column(JSONB, nullable=False)
    created_at = Column(DateTime(timezone=True), nullable=False, default=utc_now, server_default=func.now())

    __table_args__ = (Index("ix_candidate_offer_history_application", application_id, created_at.desc()),)
