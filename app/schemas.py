from pydantic import Field, StrictInt
from pydantic import BaseModel, EmailStr, UUID4, Json, StrictBool, constr
from typing import List, Optional, Dict, Any
from datetime import datetime
from uuid import UUID

# --- Public Schemas ---
class PublicJob(BaseModel):
    id: UUID4
    slug: str
    title: str
    description: Optional[str] = None
    requirements: Optional[str] = None
    location: Optional[str] = None
    pay_information: Optional[str] = None
    job_type: Optional[str] = None
    brand_id: UUID4
    brand_name: str
    brand_slug: str

class PublicJobsResponse(BaseModel):
    data: List[PublicJob]
    total: int

class PublicJobQuestion(BaseModel):
    id: UUID4
    display_order: int
    question_text: str
    question_type: Optional[str] = None
    options: Optional[Any] = None

class PublicJobQuestionsResponse(BaseModel):
    data: List[PublicJobQuestion]

class ApplicantAnswerItem(BaseModel):
    question_id: UUID4
    answer: str

# --- Admin Schemas ---
class JobCounts(BaseModel):
    NEW: int = 0
    PASSED: int = 0
    FAILED: int = 0
    POOLING: int = 0
    ENDORSED: int = 0
    HIRED: int = 0

class AdminTallyItem(BaseModel):
    job_id: UUID4
    job_title: str
    counts: JobCounts

class AdminTallyResponse(BaseModel):
    data: List[AdminTallyItem]

class AdminApplicationListItem(BaseModel):
    id: UUID4
    applicant_name: str
    job_title: str
    brand_name: str
    business_unit_name: Optional[str] = None
    employee_classification: Optional[str] = None
    job_type: Optional[str] = None
    score: Optional[int]
    status: str
    has_hard_fail_flag: bool
    created_at: datetime

class AdminApplicationListResponse(BaseModel):
    data: List[AdminApplicationListItem]
    total: int
    status_counts: dict[str, int] = {}

class AdminApplicantDetail(BaseModel):
    name: str
    email: str
    phone: Optional[str]
    gender: Optional[str]
    address: Optional[str]
    age: Optional[int]

class AdminAnswerDetail(BaseModel):
    question: str
    question_type: Optional[str]
    applicant_answer: str
    is_passed: Optional[bool]

class AdminDuplicateApplication(BaseModel):
    job_title: str
    status: str
    date: datetime

class AdminCandidateInfo(BaseModel):
    id: UUID
    stage: str
    moved_at: datetime


class AdminApplicationDetailResponse(BaseModel):
    id: UUID4
    applicant: AdminApplicantDetail
    job_title: str
    brand_name: str
    job_type: Optional[str] = None
    employee_classification: Optional[str] = None
    created_at: Optional[datetime] = None
    score: Optional[int]
    status: str
    answers: List[AdminAnswerDetail]
    candidate: Optional[AdminCandidateInfo] = None

class AdminStatusPatchRequest(BaseModel):
    status: str


class AdminCandidateAssignee(BaseModel):
    id: UUID
    name: str


class CandidateTagItem(BaseModel):
    id: UUID
    name: str


class CandidateTagCreate(BaseModel):
    name: constr(strip_whitespace=True, min_length=1, max_length=30)


class CandidateNoteItem(BaseModel):
    id: UUID
    body: str
    author_name: Optional[str] = None
    created_at: datetime
    edited_at: Optional[datetime] = None
    can_edit: bool = False
    stage: Optional[str] = None


class CandidateNoteListResponse(BaseModel):
    data: List[CandidateNoteItem]
    total: int


class CandidateNoteCreate(BaseModel):
    body: constr(strip_whitespace=True, min_length=1, max_length=2000)
    stage: Optional[str] = None


class AdminCandidateListItem(BaseModel):
    id: UUID
    application_id: UUID
    applicant_name: str
    job_title: str
    brand_name: str
    employee_classification: Optional[str] = None
    job_type: Optional[str] = None
    score: Optional[int] = None
    stage: str
    moved_at: datetime
    assigned_to: Optional[AdminCandidateAssignee] = None
    locked_at: Optional[datetime] = None
    locked_by_name: Optional[str] = None
    tags: List[CandidateTagItem] = []


class AdminCandidateListResponse(BaseModel):
    data: List[AdminCandidateListItem]
    total: int
    stage_counts: Dict[str, int]


class CandidateMoveResponse(BaseModel):
    id: UUID
    application_id: UUID
    stage: str
    moved_at: datetime
    created: bool


class CandidateStageUpdate(BaseModel):
    # Both optional; at least one must be sent (checked in the endpoint with model_fields_set so that an absent
    # field and an explicit null can be told apart). docs/API_CONTRACT.md, PATCH /api/v1/admin/candidates/{id}.
    stage: Optional[str] = None
    assigned_to_id: Optional[UUID] = None


class CandidateAssigneeItem(BaseModel):
    id: UUID
    name: str
    role: str


class CandidateAssigneeListResponse(BaseModel):
    data: List[CandidateAssigneeItem]
    total: int


class FormCreateRequest(BaseModel):
    name: str

class FormResponse(BaseModel):
    id: UUID4
    slug: str
    name: str

class FormArchiveResponse(BaseModel):
    id: UUID4
    slug: str
    name: str
    archived_at: datetime

class FormListItem(BaseModel):
    id: UUID4
    slug: str
    name: str
    job_count: int
    archived_at: Optional[datetime] = None

class FormListResponse(BaseModel):
    data: List[FormListItem]
    total: int


class BrandCreateRequest(BaseModel):
    name: str
    business_unit_id: UUID4

class BrandResponse(BaseModel):
    id: UUID4
    name: str
    slug: str

class BrandRenameRequest(BaseModel):
    name: str

class BusinessUnitCreateRequest(BaseModel):
    name: str

class BusinessUnitResponse(BaseModel):
    id: UUID4
    name: str
    slug: str

class BrandArchiveResponse(BaseModel):
    id: UUID4
    slug: str
    name: str
    archived_at: datetime
    jobs_archived: int

class JobCreateRequest(BaseModel):
    title: str
    description: Optional[str] = None
    requirements: Optional[str] = None
    location: Optional[str] = None
    pay_information: Optional[str] = None
    job_type: Optional[str] = None
    employee_classification: Optional[str] = None
    is_active: bool = False
    mrf_request_id: Optional[UUID4] = None

class JobUpdateRequest(BaseModel):
    title: str
    description: Optional[str] = None
    requirements: Optional[str] = None
    location: Optional[str] = None
    pay_information: Optional[str] = None
    job_type: Optional[str] = None
    employee_classification: Optional[str] = None
    is_active: bool
    mrf_request_id: Optional[UUID4] = None

class JobResponse(BaseModel):
    id: UUID4
    brand_id: UUID4
    title: str
    slug: str
    description: Optional[str] = None
    requirements: Optional[str] = None
    is_active: bool
    form_id: Optional[UUID4] = None
    mrf_request_id: Optional[UUID4] = None
    location: Optional[str] = None
    pay_information: Optional[str] = None
    job_type: Optional[str] = None
    employee_classification: Optional[str] = None
    created_at: datetime
    archived_at: Optional[datetime] = None

class BrandJobItem(BaseModel):
    id: UUID4
    title: str
    is_active: bool
    created_at: Optional[datetime] = None
    form_name: Optional[str] = None

class BrandJobsResponse(BaseModel):
    data: List[BrandJobItem]
    total: int

class SidebarBrandItem(BaseModel):
    id: UUID4
    name: str
    slug: str
    slug: str

class SidebarFormItem(BaseModel):
    id: UUID4
    name: str
    slug: str
    slug: str

class SidebarBusinessUnitItem(BaseModel):
    id: UUID4
    name: str
    slug: str
    brands: List[SidebarBrandItem] = []

class SidebarMetadataResponse(BaseModel):
    brands: List[SidebarBrandItem]
    forms: List[SidebarFormItem]
    business_units: List[SidebarBusinessUnitItem] = []

class OverallTotals(BaseModel):
    new: int = 0
    passed: int = 0
    failed: int = 0
    pooling: int = 0
    endorsed: int = 0
    hired: int = 0
    total_processed: int = 0

class BrandSummaryItem(BaseModel):
    brand_id: UUID4
    brand_name: str
    brand_slug: str
    top_matches_count: int = 0

class AdminSummaryResponse(BaseModel):
    overall_totals: OverallTotals
    brand_summaries: List[BrandSummaryItem]


# --- Admin: form questions (docs/API_CONTRACT.md section 3, POST /forms/{form_id}/questions) ---
class QuestionCreateRequest(BaseModel):
    question_type: str
    question_text: str
    options: Optional[List[Any]] = None
    is_hard_requirement: bool = False
    answer_points: Optional[List[Any]] = None
    correct_answer: Optional[Any] = None

class QuestionUpdateRequest(BaseModel):
    question_text: Optional[str] = None
    options: Optional[List[Any]] = None
    is_hard_requirement: Optional[bool] = None
    answer_points: Optional[List[Any]] = None
    correct_answer: Optional[Any] = None

class AnswerPointItem(BaseModel):
    answer_value: str
    target_type: str
    brand_id: Optional[UUID4] = None
    brand_name: Optional[str] = None
    points: int = 1

class QuestionResponse(BaseModel):
    id: UUID4
    display_order: int
    question_type: str
    question_text: str
    options: Optional[List[Any]] = None
    is_hard_requirement: bool = False
    answer_points: List[AnswerPointItem] = []
    correct_answer: Optional[Any] = None


class JobSummaryItem(BaseModel):
    id: UUID4
    slug: str
    title: str
    brand_name: str


class FormDetailResponse(BaseModel):
    id: UUID4
    slug: str
    name: str
    jobs: List[JobSummaryItem] = []
    questions: List[QuestionResponse] = []

# --- Auth Schemas ---
class LoginRequest(BaseModel):
    email: EmailStr
    password: str

class LoginResponse(BaseModel):
    role: str

class MeResponse(BaseModel):
    full_name: Optional[str] = None
    email: str
    role: str


# Rules for new_password are NOT checked here: they run in the handler after the credentials verify.
class ChangePasswordRequest(BaseModel):
    email: EmailStr
    temporary_password: str
    new_password: str


# email is a plain str here: the endpoint trims and lower-cases it before validating (EmailStr would reject padding first).
class UserCreateRequest(BaseModel):
    first_name: str
    last_name: str
    email: str
    role: str


class UserCreateResponse(BaseModel):
    id: UUID4
    first_name: str
    last_name: str
    email: str
    role: str
    temporary_password: str


class UserRoleUpdateRequest(BaseModel):
    role: str


class UserPasswordResetResponse(BaseModel):
    id: UUID4
    temporary_password: str


class UserListItem(BaseModel):
    id: UUID4
    first_name: Optional[str] = None
    last_name: Optional[str] = None
    email: str
    role: str
    last_login_at: Optional[datetime] = None
    created_at: Optional[datetime] = None
    added_by_name: Optional[str] = None
    archived_at: Optional[datetime] = None


class UserListResponse(BaseModel):
    data: List[UserListItem]
    total: int
    page: int
    limit: int


# MRF portal sign-up (docs/API_CONTRACT.md, POST /api/v1/mrf/signup). Plain str fields on purpose: the endpoint
# trims and lower-cases the email and checks domain, lists, lengths and password rules itself.
class MrfSignupRequest(BaseModel):
    first_name: str
    last_name: str
    department: str
    position: str


# MRF admin Users list (docs/API_CONTRACT.md, GET /api/v1/admin/mrf/users). Fields as contracted; never password data.
class MrfUserListItem(BaseModel):
    id: UUID4
    first_name: str
    last_name: str
    email: str
    department: str
    position: str
    status: str


class MrfUserListResponse(BaseModel):
    data: List[MrfUserListItem]
    total: int
    page: int
    page_size: int


class MrfFormListItem(BaseModel):
    id: UUID4
    name: str
    status: str
    question_count: int
    created_at: datetime
    has_requests: bool
    is_archived: bool


class MrfFormListResponse(BaseModel):
    data: List[MrfFormListItem]
    total: int
    page: int
    page_size: int


class MrfPortalFormListItem(BaseModel):
    # GET /api/v1/mrf/forms row (docs/API_CONTRACT.md, part 61): ACTIVE forms only, so no status field.
    id: UUID4
    name: str
    assignment: Optional[str] = None
    question_count: int

class MrfPortalFormListResponse(BaseModel):
    data: List[MrfPortalFormListItem]
    total: int
    page: int
    page_size: int

class MrfFormCreate(BaseModel):
    # No length limit here on purpose: the endpoint trims first, then returns its own 422 messages (docs/API_CONTRACT.md, POST /api/v1/admin/mrf/forms).
    name: str


class MrfFormCreated(BaseModel):
    id: UUID4
    name: str
    status: str
    created_at: datetime
    assignment: Optional[str] = None


class MrfFormUpdate(BaseModel):
    # All three fields optional on purpose: the endpoint decides what is usable and returns its own 422 messages (docs/API_CONTRACT.md, PATCH /api/v1/admin/mrf/forms/{form_id}).
    name: Optional[str] = None
    status: Optional[str] = None
    assignment: Optional[str] = None


class MrfFormQuestionCreate(BaseModel):
    # Loose on purpose: the endpoint trims, checks and returns its own 422 messages (docs/API_CONTRACT.md, POST /api/v1/admin/mrf/forms/{form_id}/questions).
    # StrictBool: a non-bool is_required or is_classification gets FastAPI's own list-style 422. is_required None means "use the type's default".
    question_type: str
    question_text: str
    options: Optional[List[str]] = None
    is_required: Optional[StrictBool] = None
    is_classification: StrictBool = False
    allow_multiple: StrictBool = False
    section: Optional[str] = None
    description: Optional[str] = None


class MrfFormQuestionUpdate(BaseModel):
    # All three fields optional on purpose: the endpoint decides what is usable and returns its own 422 messages (docs/API_CONTRACT.md, PATCH /api/v1/admin/mrf/forms/{form_id}/questions/{question_id})
    # A field sent as null counts as not sent (p3). StrictBool: a non-bool is_required gets FastAPI's own list-style 422.
    question_text: Optional[str] = None
    options: Optional[List[str]] = None
    is_required: Optional[StrictBool] = None
    allow_multiple: Optional[StrictBool] = None
    section: Optional[str] = None
    description: Optional[str] = None


class MrfFormQuestionItem(BaseModel):
    id: UUID4
    question_type: str
    question_text: str
    options: Optional[Any] = None
    is_required: bool
    is_classification: bool
    is_position: bool
    allow_multiple: bool = False
    section: str = "OTHER"
    display_order: int
    description: Optional[str] = None


class MrfPortalFormDetail(BaseModel):
    # GET /api/v1/mrf/forms/{form_id} (docs/API_CONTRACT.md, part 68): ACTIVE forms only, so no status field.
    id: UUID4
    name: str
    assignment: Optional[str] = None
    questions: List[MrfFormQuestionItem]


class MrfRequestAnswerIn(BaseModel):
    # One answer in POST /api/v1/mrf/requests (docs/API_CONTRACT.md, part 69). Plain UUID on purpose, not UUID4:
    # a well-formed id that is not on the form must reach the handler and get its own 422 ("Unknown question.").
    # answer is loose: the endpoint trims it, treats blank as not answered and returns its own 422 messages.
    question_id: UUID
    answer: str


class MrfRequestCreate(BaseModel):
    # Plain UUID on purpose: an unknown but well-formed form_id gets the contracted 404, not a list-style 422.
    form_id: UUID
    answers: List[MrfRequestAnswerIn]


class MrfRequestListItem(BaseModel):
    # List-row shape shared by the requestor's request endpoints (docs/API_CONTRACT.md, part 69): the submit 201 and
    # later GET /api/v1/mrf/requests. assignment is NOT NULL on mrf_requests, so never null here.
    id: UUID4
    form_name: str
    assignment: str
    created_at: datetime
    status: str
    remarks: Optional[str] = None


class MrfPortalRequestListItem(MrfRequestListItem):
    position_title: Optional[str] = None


class MrfRequestListResponse(BaseModel):
    data: List[MrfPortalRequestListItem]
    status_counts: dict[str, int]
    total: int
    page: int
    page_size: int


class MrfRequestDetailAnswer(BaseModel):
    question_id: UUID4
    question_text: str
    question_type: str
    section: str
    answer: Optional[str] = None
    file_name: Optional[str] = None
    file_size: Optional[int] = None


class MrfRequestDetail(MrfRequestListItem):
    # The requestor's view-only request (docs/API_CONTRACT.md, GET /api/v1/mrf/requests/{request_id}).
    classification: str
    answers: List[MrfRequestDetailAnswer]


class MrfRequestRecruiter(BaseModel):
    # The recruiter credited for an MRF request (migration 032, docs/API_CONTRACT.md PATCH .../recruiter, CONTRACTED 2026-11-27).
    id: UUID4
    name: str


class MrfAdminRequestListItem(BaseModel):
    # Admin list row (docs/API_CONTRACT.md, GET /api/v1/admin/mrf/requests, part 79). remarks, decided_at, decided_by and decided_by_role are null while Pending (decided_by and decided_by_role: part 82).
    id: UUID4
    submitted_by: str
    classification: str
    department: Optional[str] = None
    assignment: str
    form_name: str
    position_title: Optional[str] = None
    created_at: datetime
    status: str
    remarks: Optional[str] = None
    decided_at: Optional[datetime] = None
    decided_by: Optional[str] = None
    decided_by_role: Optional[str] = None
    headcount: Optional[int] = None
    # Set once, when the status becomes CLOSED MRF (migration 031, docs/API_CONTRACT.md PATCH .../status); null otherwise.
    closed_at: Optional[datetime] = None
    # Recruiter credited for this request (migration 032); null means Unassigned (docs/API_CONTRACT.md PATCH .../recruiter).
    recruiter: Optional[MrfRequestRecruiter] = None


class MrfAdminRequestListResponse(BaseModel):
    data: List[MrfAdminRequestListItem]
    total: int
    page: int
    page_size: int


class MrfAdminRequestAnswerItem(BaseModel):
    section: str = "OTHER"
    # One answered question (docs/API_CONTRACT.md, GET /api/v1/admin/mrf/requests/{request_id}, part 80). question_text is the current wording.
    question_id: UUID4
    question_text: str
    question_type: str
    # A FILE_UPLOAD answer has answer null and file_name/file_size set; every other type has both file fields null.
    answer: Optional[str] = None
    file_name: Optional[str] = None
    file_size: Optional[int] = None


class MrfAdminRequestDetail(MrfAdminRequestListItem):
    # The list-row fields plus the answered questions in the form display order.
    answers: List[MrfAdminRequestAnswerItem]


class MrfRequestStatusUpdate(BaseModel):
    # Loose on purpose: both fields optional so the endpoint returns its own 422 texts (docs/API_CONTRACT.md, PATCH /api/v1/admin/mrf/requests/{request_id}/status, CONTRACTED 2026-11-27, replacing the decision endpoint of part 81).
    # A non-string status or remarks still gets FastAPI's own list-style 422 before the handler runs.
    status: Optional[str] = None
    remarks: Optional[str] = None
    headcount: Optional[object] = None  # checked in the handler, for one 422 text


class MrfRequestRecruiterUpdate(BaseModel):
    # Body of PATCH /api/v1/admin/mrf/requests/{request_id}/recruiter. The key must be sent: null clears the recruiter,
    # a missing key is a 422 (the handler checks model_fields_set, like the candidates PATCH). A malformed id is FastAPI's own 422.
    recruiter_user_id: Optional[UUID4] = None


class MrfRequestHeadcountUpdate(BaseModel):
    # Body of PATCH /api/v1/admin/mrf/requests/{request_id}/headcount.
    headcount: StrictInt = Field(ge=1, le=999)


class MrfFormDetail(BaseModel):
    id: UUID4
    name: str
    status: str
    created_at: datetime
    assignment: Optional[str] = None
    questions: List[MrfFormQuestionItem]


class MrfQuestionReorder(BaseModel):
    # Plain UUID on purpose, not UUID4: a valid id that is not v4 must reach the id-list check and get the plain-string 422 (r2).
    ordered_ids: List[UUID]


class MrfQuestionReorderResponse(BaseModel):
    questions: List[MrfFormQuestionItem]


class MrfBulkDelete(BaseModel):
    # Plain UUID on purpose, like MrfQuestionReorder. Empty list and cap are checked in the router with plain-string 422 texts.
    ids: List[UUID]


class MrfBulkDeleteSkipped(BaseModel):
    id: UUID
    reason: str


class MrfBulkDeleteResponse(BaseModel):
    deleted: List[UUID]
    skipped: List[MrfBulkDeleteSkipped]


class RecruiterPointsItem(BaseModel):
    # One row of the Recruiters scoring guideline (docs/API_CONTRACT.md, GET /api/v1/admin/metrics/recruiter-points).
    assignment: str
    classification: str
    points: int


class RecruiterPointsListResponse(BaseModel):
    data: List[RecruiterPointsItem]
    total: int


class RecruiterPointsUpdateItem(BaseModel):
    # points is loose on purpose (any JSON value) so the endpoint returns its own 422 text for a decimal, a boolean or a string.
    assignment: str
    classification: str
    points: object


class RecruiterPointsUpdate(BaseModel):
    data: List[RecruiterPointsUpdateItem]


class RecruiterMetricsPeriod(BaseModel):
    # Echo of the requested range as ISO dates (docs/API_CONTRACT.md, GET /api/v1/admin/metrics/recruiters); null means open-ended.
    date_from: Optional[str] = None
    date_to: Optional[str] = None


class RecruiterMetricsTotals(BaseModel):
    earned_points: int
    pending_points: int
    closed_count: int
    pending_count: int


class RecruiterMetricsUnassigned(BaseModel):
    closed_count: int
    pending_count: int


class RecruiterMetricsClassification(BaseModel):
    classification: str
    closed_count: int
    earned_points: int


class RecruiterMetricsRow(BaseModel):
    rank: int
    id: UUID4
    name: str
    earned_points: int
    pending_points: int
    closed_count: int
    pending_count: int
    share_percent: Optional[float] = None
    assignments: List[str]
    by_classification: List[RecruiterMetricsClassification]


class RecruiterMetricsResponse(BaseModel):
    period: RecruiterMetricsPeriod
    classifications: List[str]
    totals: RecruiterMetricsTotals
    unassigned: RecruiterMetricsUnassigned
    data: List[RecruiterMetricsRow]
    total: int


class RecruiterRequestItem(BaseModel):
    # One MRF behind a recruiter's score (docs/API_CONTRACT.md, GET /api/v1/admin/metrics/recruiters/{user_id}/requests, F5).
    id: UUID4
    form_name: str
    assignment: str
    classification: str
    status: str
    created_at: datetime
    closed_at: Optional[datetime] = None
    remarks: Optional[str] = None
    points: int


class RecruiterRequestsResponse(BaseModel):
    period: RecruiterMetricsPeriod
    recruiter: MrfRequestRecruiter
    totals: RecruiterMetricsTotals
    tab: str
    data: List[RecruiterRequestItem]
    total: int
    page: int
    page_size: int


# docs/API_CONTRACT.md, GET /api/v1/admin/candidates/{candidate_id}/events.
import uuid as _uuid
from datetime import datetime as _datetime


class CandidateEventItem(BaseModel):
    id: _uuid.UUID
    event_type: str
    from_stage: Optional[str] = None
    to_stage: Optional[str] = None
    actor_name: Optional[str] = None
    created_at: _datetime
    note_body: Optional[str] = None


class CandidateEventListResponse(BaseModel):
    data: List[CandidateEventItem]
    total: int
    last_move: Optional[CandidateEventItem] = None


class StalledCandidatesResponse(BaseModel):
    days: int
    count: int


class StalledDaysUpdate(BaseModel):
    days: int = Field(..., strict=True, ge=1, le=90)


class HiringPipelineResponse(BaseModel):
    applied: int
    candidate: int
    hired: int
    pooled: int
    failed: int


class DaysToHireMonth(BaseModel):
    month: str
    average_days: Optional[int] = None
    hires: int


class DaysToHireResponse(BaseModel):
    average_days: Optional[int] = None
    hires: int
    months: List[DaysToHireMonth]


class HiringPosition(BaseModel):
    job_id: UUID
    brand_id: UUID
    title: str
    brand_name: str
    filled: int
    needed: Optional[int] = None
    days_open: Optional[int] = None
    recruiter_name: Optional[str] = None


class HiringUnit(BaseModel):
    id: UUID
    name: str
    filled: int
    needed: int


class HiringPositionsResponse(BaseModel):
    positions: List[HiringPosition]
    positions_total: int
    units: List[HiringUnit]
    unassigned_mrfs: int


class QuestionReorderRequest(BaseModel):
    ordered_ids: list[UUID]


# docs/API_CONTRACT.md, Candidate stage checklist.
import uuid as _uuid
from datetime import datetime as _datetime
from typing import List as _List, Optional as _Optional


class CandidateChecklistEntry(BaseModel):
    item_id: _uuid.UUID
    label: str
    ticked: bool
    ticked_by_name: _Optional[str] = None
    ticked_at: _Optional[_datetime] = None


class CandidateChecklistResponse(BaseModel):
    data: _List[CandidateChecklistEntry]
    total: int


from datetime import date
from typing import Literal


class CandidateOfferUpdate(BaseModel):
    position_title: Optional[constr(strip_whitespace=True, max_length=150)] = None
    basic_salary: Optional[constr(strip_whitespace=True, max_length=100)] = None
    other_compensations: Optional[constr(strip_whitespace=True, max_length=1000)] = None
    work_arrangement: Optional[Literal["ONSITE", "HYBRID", "REMOTE"]] = None
    start_date: Optional[date] = None
    status: Literal["NOT_SENT", "SENT", "ACCEPTED", "DECLINED"]
    remarks: Optional[constr(strip_whitespace=True, max_length=2000)] = None


class CandidateOfferItem(CandidateOfferUpdate):
    updated_by_name: Optional[str] = None
    updated_at: Optional[datetime] = None


class CandidateOfferChange(BaseModel):
    field: str
    old: Optional[str] = None
    new: Optional[str] = None


class CandidateOfferHistoryEntry(BaseModel):
    id: UUID4
    actor_name: Optional[str] = None
    created_at: datetime
    changes: List[CandidateOfferChange]


class CandidateOfferHistoryResponse(BaseModel):
    data: List[CandidateOfferHistoryEntry]
    total: int
