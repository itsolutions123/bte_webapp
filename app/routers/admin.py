from fastapi import APIRouter, Depends, Query, HTTPException, Response, status
from fastapi.responses import FileResponse
from typing import Optional
import logging
import os
import re
import uuid
from pathlib import Path
from urllib.parse import quote
from datetime import datetime, timezone, timedelta
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, func, or_, literal, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import aliased

from datetime import date
from typing import Literal
from sqlalchemy import and_
from app.routers.admin_metrics import _resolve_metrics_period
from app.database import get_db
from app.timeutil import to_app_tz, APP_TIMEZONE
from app.html_clean import clean_rich_text
from app.models import MrfRequest
from app.mrf_lists import MRF_REQUEST_LINKABLE_STATUSES
from app.mrf_lists import MRF_HIRING_COUNTED_STATUSES
from app.schemas import HiringPosition, HiringUnit, HiringPositionsResponse
from app.models import Application, Applicant, Candidate, User, CandidateEvent, CandidateTag, CandidateNote, HiringSetting
from app.routers.auth import get_current_user, require_roles
from app.roles import ROLE_SUPERADMIN, ROLE_MANAGER
from app.models import Brand, BusinessUnit, Job, StatusCount, Parameter, Parameter, Form, JobQuestion, Answer, Answer
from app.schemas import (
    SidebarMetadataResponse, SidebarBrandItem, SidebarFormItem, SidebarFormItem, SidebarBusinessUnitItem,
    AdminSummaryResponse, OverallTotals,
    AdminTallyResponse, AdminTallyItem, JobCounts,
    BrandCreateRequest, BrandRenameRequest, BrandResponse,
    BusinessUnitCreateRequest, BusinessUnitResponse,
    JobCreateRequest, JobUpdateRequest, JobResponse, BrandJobItem, BrandJobsResponse,
    FormCreateRequest, FormResponse, FormArchiveResponse,
    BrandArchiveResponse,
    FormListItem, FormListResponse,
    QuestionCreateRequest, QuestionResponse, QuestionUpdateRequest,
    JobSummaryItem, FormDetailResponse,
    AdminApplicationListItem, AdminApplicationListResponse,
    AdminStatusPatchRequest, CandidateMoveResponse, AdminCandidateInfo, CandidateStageUpdate,
    CandidateAssigneeItem, CandidateAssigneeListResponse,
    AdminCandidateListItem, AdminCandidateListResponse, AdminCandidateAssignee,
    AdminApplicantDetail, AdminAnswerDetail, AdminApplicationDetailResponse,
    CandidateEventItem, CandidateEventListResponse,
    CandidateTagItem, CandidateTagCreate,
    CandidateNoteItem, CandidateNoteListResponse, CandidateNoteCreate,
    StalledCandidatesResponse, StalledDaysUpdate, HiringPipelineResponse,
    DaysToHireMonth, DaysToHireResponse,
)

from app.schemas import QuestionReorderRequest

router = APIRouter()
logger = logging.getLogger(__name__)

# Brand page job search (docs/API_CONTRACT.md, Search (q)). Threshold confirmed by the user 2026-10-14;
# revisit once there are real job titles.
JOB_SEARCH_SIMILARITY_THRESHOLD = 0.5
JOB_SEARCH_MAX_LENGTH = 100


def answer_is_correct(question_type, key, applicant_answer):
    # Shared by compute_application_scores and get_application_detail (docs/API_CONTRACT.md, 2026-11-26).
    # True or False for a keyed YES_NO or MULTIPLE_CHOICE answer; None when the question is not scored
    # (no key, OPEN_ENDED, or a key shape this rule does not handle).
    if question_type == "YES_NO" and isinstance(key, str):
        return applicant_answer == key
    if question_type == "MULTIPLE_CHOICE" and isinstance(key, list):
        return applicant_answer in [str(k) for k in key]
    return None


async def compute_application_scores(db: AsyncSession, application_ids):
    # Read-time form score (docs/API_CONTRACT.md, ASSUMPTIONS until verified live).
    # One query for all given applications. Returns {application_id: int percent or None}.
    # Only questions with a non-null answer key count; unanswered keyed questions are not counted.
    # Rounding is half up with integer math (Python round() would round halves to even).
    scores = {aid: None for aid in application_ids}
    if not scores:
        return scores
    rows = (
        await db.execute(
            select(
                Answer.application_id,
                Answer.applicant_answer,
                JobQuestion.question_type,
                JobQuestion.correct_answer,
            )
            .join(JobQuestion, JobQuestion.id == Answer.job_question_id)
            .where(Answer.application_id.in_(list(scores.keys())))
            .where(JobQuestion.correct_answer.is_not(None))
        )
    ).all()

    scored = {}
    correct = {}
    for app_id, applicant_answer, question_type, key in rows:
        is_correct = answer_is_correct(question_type, key, applicant_answer)
        if is_correct is None:
            continue
        scored[app_id] = scored.get(app_id, 0) + 1
        if is_correct:
            correct[app_id] = correct.get(app_id, 0) + 1

    for app_id, n in scored.items():
        c = correct.get(app_id, 0)
        scores[app_id] = (200 * c + n) // (2 * n)
    return scores


@router.get("/metadata/sidebar", response_model=SidebarMetadataResponse)
async def get_sidebar_metadata(db: AsyncSession = Depends(get_db)):
    brand_result = await db.execute(
        select(Brand)
        .where(Brand.archived_at.is_(None))
        .order_by(func.lower(Brand.name), Brand.name)
    )
    brands = brand_result.scalars().all()
    brand_items = [SidebarBrandItem(id=b.id, name=b.name, slug=b.slug) for b in brands]

    form_result = await db.execute(
        select(Form)
        .where(Form.archived_at.is_(None))
        .order_by(func.lower(Form.name), Form.name)
    )
    forms = form_result.scalars().all()
    form_items = [SidebarFormItem(id=f.id, name=f.name, slug=f.slug) for f in forms]

    unit_result = await db.execute(
        select(BusinessUnit)
        .where(BusinessUnit.archived_at.is_(None))
        .order_by(func.lower(BusinessUnit.name), BusinessUnit.name)
    )
    units = unit_result.scalars().all()

    unit_brand_result = await db.execute(
        select(Brand)
        .where(Brand.archived_at.is_(None), Brand.business_unit_id.is_not(None))
        .order_by(func.lower(Brand.name), Brand.name)
    )
    brands_by_unit = {}
    for b in unit_brand_result.scalars().all():
        brands_by_unit.setdefault(b.business_unit_id, []).append(
            SidebarBrandItem(id=b.id, name=b.name, slug=b.slug)
        )
    unit_items = [
        SidebarBusinessUnitItem(id=u.id, name=u.name, slug=u.slug, brands=brands_by_unit.get(u.id, []))
        for u in units
    ]

    return SidebarMetadataResponse(brands=brand_items, forms=form_items, business_units=unit_items)

def _applied_between(start, end):
    conditions = []
    if start is not None:
        conditions.append(Application.created_at >= start)
    if end is not None:
        conditions.append(Application.created_at < end)
    return conditions

@router.get("/dashboard/summary", response_model=AdminSummaryResponse)
async def get_dashboard_summary(
    date_from: Optional[date] = Query(None),
    date_to: Optional[date] = Query(None),
    preset: Optional[Literal["today", "last_7_days", "last_30_days", "this_month"]] = Query(None),
    db: AsyncSession = Depends(get_db)
):
    _, _, start, end = _resolve_metrics_period(preset, date_from, date_to)
    # Dashboard job filter (docs/API_CONTRACT.md): only non-archived, published jobs are counted.
    result = await db.execute(
        select(StatusCount.status, func.sum(StatusCount.count))
        .join(Job, Job.id == StatusCount.job_id)
        .where(Job.archived_at.is_(None), Job.is_active.is_(True))
        .group_by(StatusCount.status)
    ) if start is None and end is None else await db.execute(
        select(Application.status, func.count(Application.id))
        .join(Job, Job.id == Application.job_id)
        .where(Job.archived_at.is_(None), Job.is_active.is_(True), *_applied_between(start, end))
        .group_by(Application.status)
    )
    rows = result.all()

    totals = OverallTotals()
    total_processed = 0
    for status, count in rows:
        if status:
            s = status.upper()
            if s == "NEW": totals.new = count
            elif s == "PASSED": totals.passed = count
            elif s == "FAILED": totals.failed = count
            elif s == "POOLING": totals.pooling = count
            elif s == "ENDORSED": totals.endorsed = count
            elif s == "HIRED": totals.hired = count
            if s != "NEW":
                total_processed += count
    totals.total_processed = total_processed

    return AdminSummaryResponse(overall_totals=totals, brand_summaries=[])

@router.get("/dashboard/tally", response_model=AdminTallyResponse)
async def get_dashboard_tally(
    brand_id: Optional[str] = Query(None),
    date_from: Optional[date] = Query(None),
    date_to: Optional[date] = Query(None),
    preset: Optional[Literal["today", "last_7_days", "last_30_days", "this_month"]] = Query(None),
    db: AsyncSession = Depends(get_db)
):
    _, _, start, end = _resolve_metrics_period(preset, date_from, date_to)
    if start is None and end is None:
        query = select(Job.id, Job.title, StatusCount.status, StatusCount.count).outerjoin(
            StatusCount, Job.id == StatusCount.job_id
        )
    else:
        query = (
            select(Job.id, Job.title, Application.status, func.count(Application.id))
            .outerjoin(Application, and_(Application.job_id == Job.id, *_applied_between(start, end)))
            .group_by(Job.id, Job.title, Application.status)
        )
    # Dashboard job filter (docs/API_CONTRACT.md): only non-archived, published jobs get a row.
    query = query.where(Job.archived_at.is_(None), Job.is_active.is_(True))
    if brand_id:
        query = query.where(Job.brand_id == brand_id)

    result = await db.execute(query)
    rows = result.all()

    job_dict = {}
    for job_id, title, status, count in rows:
        if job_id not in job_dict:
            job_dict[job_id] = {"title": title, "counts": JobCounts()}
        if status:
            s = status.upper()
            if hasattr(job_dict[job_id]["counts"], s):
                setattr(job_dict[job_id]["counts"], s, count)

    tally_items = [
        AdminTallyItem(job_id=jid, job_title=data["title"], counts=data["counts"])
        for jid, data in job_dict.items()
    ]

    return AdminTallyResponse(data=tally_items)

def _slugify(name: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", name.strip().lower()).strip("-")
    return slug or "form"

@router.post("/brands", response_model=BrandResponse, status_code=status.HTTP_201_CREATED, dependencies=[Depends(require_roles(ROLE_SUPERADMIN, ROLE_MANAGER))])
async def create_brand(payload: BrandCreateRequest, db: AsyncSession = Depends(get_db)):
    name = payload.name.strip()
    if not name:
        raise HTTPException(status_code=422, detail="name must not be empty")

    slug = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")
    if not slug:
        raise HTTPException(status_code=422, detail="name must contain at least one letter or number")

    unit = await db.execute(select(BusinessUnit.id).where(BusinessUnit.id == payload.business_unit_id))
    if unit.scalar_one_or_none() is None:
        raise HTTPException(status_code=404, detail="business unit not found")

    existing = await db.execute(
        select(Brand).where(
            Brand.business_unit_id == payload.business_unit_id,
            (func.lower(Brand.name) == name.lower()) | (Brand.slug == slug),
        ).limit(1)
    )
    if existing.scalars().first():
        raise HTTPException(status_code=409, detail="a brand with this name already exists")

    brand = Brand(name=name, slug=slug, business_unit_id=payload.business_unit_id)
    db.add(brand)
    await db.commit()
    await db.refresh(brand)

    return BrandResponse(id=brand.id, name=brand.name, slug=brand.slug)


@router.post("/business-units", response_model=BusinessUnitResponse, status_code=status.HTTP_201_CREATED, dependencies=[Depends(require_roles(ROLE_SUPERADMIN, ROLE_MANAGER))])
async def create_business_unit(payload: BusinessUnitCreateRequest, db: AsyncSession = Depends(get_db)):
    # Mirrors create_brand (docs/API_CONTRACT.md, POST /api/v1/admin/business-units).
    name = payload.name.strip()
    if not name:
        raise HTTPException(status_code=422, detail="name must not be empty")

    slug = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")
    if not slug:
        raise HTTPException(status_code=422, detail="name must contain at least one letter or number")

    existing = await db.execute(
        select(BusinessUnit).where((func.lower(BusinessUnit.name) == name.lower()) | (BusinessUnit.slug == slug)).limit(1)
    )
    if existing.scalars().first():
        raise HTTPException(status_code=409, detail="a business unit with this name already exists")

    business_unit = BusinessUnit(name=name, slug=slug)
    db.add(business_unit)
    await db.commit()
    await db.refresh(business_unit)

    return BusinessUnitResponse(id=business_unit.id, name=business_unit.name, slug=business_unit.slug)

JOB_TYPES = ("Full-time", "Part-time", "Onsite")  # contract: "Job details fields"
EMPLOYEE_CLASSIFICATIONS = ("Rank and File", "Supervisory", "Managerial")  # contract: "Employee Classification"
JOB_DETAIL_MAX_LENGTH = 150


def clean_job_detail_text(value: str | None, field: str) -> str | None:
    value = (value or "").strip()
    if not value:
        return None
    if len(value) > JOB_DETAIL_MAX_LENGTH:
        raise HTTPException(status_code=422, detail=f"{field} must be at most {JOB_DETAIL_MAX_LENGTH} characters")
    return value


def clean_job_type(value: str | None) -> str | None:
    value = (value or "").strip()
    if not value:
        return None
    if value not in JOB_TYPES:
        raise HTTPException(status_code=422, detail="job_type must be one of: " + ", ".join(JOB_TYPES))
    return value


def clean_employee_classification(value: str | None) -> str | None:
    value = (value or "").strip()
    if not value:
        return None
    if value not in EMPLOYEE_CLASSIFICATIONS:
        raise HTTPException(status_code=422, detail="employee_classification must be one of: " + ", ".join(EMPLOYEE_CLASSIFICATIONS))
    return value


MRF_LINK_INVALID = "Choose an On Going or Partially Closed MRF."


async def check_mrf_link(db, mrf_request_id, current_id=None):
    """A new or changed job link must point to a linkable MRF request. Clearing or keeping the link is always allowed."""
    if mrf_request_id is None or mrf_request_id == current_id:
        return
    found = await db.scalar(select(MrfRequest.status).where(MrfRequest.id == mrf_request_id))
    if found not in MRF_REQUEST_LINKABLE_STATUSES:
        raise HTTPException(status_code=422, detail=MRF_LINK_INVALID)


@router.post("/brands/{brand_id}/jobs", response_model=JobResponse, status_code=status.HTTP_201_CREATED)
async def create_job(brand_id: uuid.UUID, payload: JobCreateRequest, db: AsyncSession = Depends(get_db)):
    title = payload.title.strip()
    if not title:
        raise HTTPException(status_code=422, detail="title must not be empty")

    # Label only: not unique, never used for lookups (the id is the job identifier).
    slug = re.sub(r"[^a-z0-9]+", "-", title.lower()).strip("-")
    if not slug:
        raise HTTPException(status_code=422, detail="title must contain at least one letter or number")

    brand = await db.get(Brand, brand_id)
    if brand is None:
        raise HTTPException(status_code=404, detail="brand not found")

    description = clean_rich_text((payload.description or "").strip() or None)
    requirements = clean_rich_text((payload.requirements or "").strip() or None)
    location = clean_job_detail_text(payload.location, "location")
    pay_information = clean_job_detail_text(payload.pay_information, "pay_information")
    job_type = clean_job_type(payload.job_type)
    employee_classification = clean_employee_classification(payload.employee_classification)

    await check_mrf_link(db, payload.mrf_request_id)

    job = Job(
        brand_id=brand.id,
        title=title,
        slug=slug,
        description=description,
        requirements=requirements,
        location=location,
        pay_information=pay_information,
        job_type=job_type,
        employee_classification=employee_classification,
        is_active=payload.is_active,
        mrf_request_id=payload.mrf_request_id,
    )
    db.add(job)
    await db.commit()
    await db.refresh(job)

    return JobResponse(
        id=job.id,
        brand_id=job.brand_id,
        title=job.title,
        slug=job.slug,
        description=job.description,
        requirements=job.requirements,
        is_active=job.is_active,
        form_id=job.form_id,
        location=job.location,
        pay_information=job.pay_information,
        job_type=job.job_type,
        employee_classification=job.employee_classification,
        mrf_request_id=job.mrf_request_id,
        created_at=to_app_tz(job.created_at),
        archived_at=to_app_tz(job.archived_at) if job.archived_at else None,
    )

@router.get("/brands/{brand_id}/jobs/{job_id}", response_model=JobResponse)
async def get_brand_job(brand_id: uuid.UUID, job_id: uuid.UUID, db: AsyncSession = Depends(get_db)):
    brand = await db.get(Brand, brand_id)
    if brand is None:
        raise HTTPException(status_code=404, detail="brand not found")

    job = await db.get(Job, job_id)
    if job is None or job.brand_id != brand.id:
        raise HTTPException(status_code=404, detail="job not found")

    return JobResponse(
        id=job.id,
        brand_id=job.brand_id,
        title=job.title,
        slug=job.slug,
        description=job.description,
        requirements=job.requirements,
        is_active=bool(job.is_active),
        form_id=job.form_id,
        location=job.location,
        pay_information=job.pay_information,
        job_type=job.job_type,
        employee_classification=job.employee_classification,
        mrf_request_id=job.mrf_request_id,
        created_at=to_app_tz(job.created_at),
        archived_at=to_app_tz(job.archived_at) if job.archived_at else None,
    )

@router.patch("/brands/{brand_id}/jobs/{job_id}", response_model=JobResponse)
async def update_job(brand_id: uuid.UUID, job_id: uuid.UUID, payload: JobUpdateRequest, db: AsyncSession = Depends(get_db)):
    title = payload.title.strip()
    if not title:
        raise HTTPException(status_code=422, detail="title must not be empty")

    # Label only: not unique, never used for lookups (the id is the job identifier).
    slug = re.sub(r"[^a-z0-9]+", "-", title.lower()).strip("-")
    if not slug:
        raise HTTPException(status_code=422, detail="title must contain at least one letter or number")

    brand = await db.get(Brand, brand_id)
    if brand is None:
        raise HTTPException(status_code=404, detail="brand not found")

    job = await db.get(Job, job_id)
    if job is None or job.brand_id != brand.id:
        raise HTTPException(status_code=404, detail="job not found")

    if job.archived_at is not None:
        raise HTTPException(status_code=409, detail="job is archived")

    await check_mrf_link(db, payload.mrf_request_id, job.mrf_request_id)

    job.title = title
    job.slug = slug
    job.description = clean_rich_text((payload.description or "").strip() or None)
    job.requirements = clean_rich_text((payload.requirements or "").strip() or None)
    job.location = clean_job_detail_text(payload.location, "location")
    job.pay_information = clean_job_detail_text(payload.pay_information, "pay_information")
    job.job_type = clean_job_type(payload.job_type)
    job.employee_classification = clean_employee_classification(payload.employee_classification)
    job.is_active = payload.is_active
    job.mrf_request_id = payload.mrf_request_id
    await db.commit()
    await db.refresh(job)

    return JobResponse(
        id=job.id,
        brand_id=job.brand_id,
        title=job.title,
        slug=job.slug,
        description=job.description,
        requirements=job.requirements,
        is_active=bool(job.is_active),
        form_id=job.form_id,
        location=job.location,
        pay_information=job.pay_information,
        job_type=job.job_type,
        employee_classification=job.employee_classification,
        mrf_request_id=job.mrf_request_id,
        created_at=to_app_tz(job.created_at),
        archived_at=to_app_tz(job.archived_at) if job.archived_at else None,
    )


@router.post("/brands/{brand_id}/jobs/{job_id}/archive", response_model=JobResponse, dependencies=[Depends(require_roles(ROLE_SUPERADMIN, ROLE_MANAGER))])
async def archive_job(brand_id: uuid.UUID, job_id: uuid.UUID, db: AsyncSession = Depends(get_db)):
    brand = await db.get(Brand, brand_id)
    if brand is None:
        raise HTTPException(status_code=404, detail="brand not found")

    job = await db.get(Job, job_id)
    if job is None or job.brand_id != brand.id:
        raise HTTPException(status_code=404, detail="job not found")

    if job.archived_at is not None:
        raise HTTPException(status_code=409, detail="job is already archived")

    # Only archived_at changes: is_active, expires_at, form_id and created_at are untouched.
    job.archived_at = datetime.now(timezone.utc)
    await db.commit()
    await db.refresh(job)

    return JobResponse(
        id=job.id,
        brand_id=job.brand_id,
        title=job.title,
        slug=job.slug,
        description=job.description,
        requirements=job.requirements,
        is_active=bool(job.is_active),
        form_id=job.form_id,
        location=job.location,
        pay_information=job.pay_information,
        job_type=job.job_type,
        employee_classification=job.employee_classification,
        mrf_request_id=job.mrf_request_id,
        created_at=to_app_tz(job.created_at),
        archived_at=to_app_tz(job.archived_at) if job.archived_at else None,
    )


@router.post("/brands/{brand_id}/archive", response_model=BrandArchiveResponse, dependencies=[Depends(require_roles(ROLE_SUPERADMIN, ROLE_MANAGER))])
async def archive_brand(brand_id: uuid.UUID, db: AsyncSession = Depends(get_db)):
    brand = await db.get(Brand, brand_id)
    if brand is None:
        raise HTTPException(status_code=404, detail="brand not found")

    if brand.archived_at is not None:
        raise HTTPException(status_code=409, detail="brand is already archived")

    now = datetime.now(timezone.utc)

    # Cascade: every non-archived job under this brand is archived in the same transaction.
    result = await db.execute(
        update(Job)
        .where(Job.brand_id == brand.id, Job.archived_at.is_(None))
        .values(archived_at=now)
    )
    jobs_archived = result.rowcount or 0

    brand.archived_at = now
    await db.commit()
    await db.refresh(brand)

    return BrandArchiveResponse(
        id=brand.id,
        slug=brand.slug,
        name=brand.name,
        archived_at=to_app_tz(brand.archived_at),
        jobs_archived=jobs_archived,
    )

@router.delete("/brands/{brand_id}", status_code=status.HTTP_204_NO_CONTENT, dependencies=[Depends(require_roles(ROLE_SUPERADMIN, ROLE_MANAGER))])
async def delete_brand(brand_id: uuid.UUID, db: AsyncSession = Depends(get_db)):
    # docs/API_CONTRACT.md, DELETE /api/v1/admin/brands/{brand_id}. Check order: 422 (FastAPI), 404, 409, delete.
    brand = await db.get(Brand, brand_id)
    if brand is None:
        raise HTTPException(status_code=404, detail="brand not found")

    # Any job counts, archived or not (decided 2026-11-04, option A).
    job_count = await db.scalar(select(func.count(Job.id)).where(Job.brand_id == brand.id))
    if job_count:
        raise HTTPException(status_code=409, detail="brand has jobs and cannot be deleted")

    await db.delete(brand)
    await db.commit()


@router.patch("/brands/{brand_id}", response_model=BrandResponse, dependencies=[Depends(require_roles(ROLE_SUPERADMIN, ROLE_MANAGER))])
async def rename_brand(brand_id: uuid.UUID, payload: BrandRenameRequest, db: AsyncSession = Depends(get_db)):
    # docs/API_CONTRACT.md, PATCH /api/v1/admin/brands/{brand_id}. Check order: 422, 404, 409 archived, 409 clash.
    name = payload.name.strip()
    if not name:
        raise HTTPException(status_code=422, detail="name must not be empty")
    slug = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")
    if not slug:
        raise HTTPException(status_code=422, detail="name must contain at least one letter or number")

    brand = await db.get(Brand, brand_id)
    if brand is None:
        raise HTTPException(status_code=404, detail="brand not found")
    if brand.archived_at is not None:
        raise HTTPException(status_code=409, detail="brand is archived and read-only")

    clash = await db.execute(
        select(Brand.id).where(
            Brand.business_unit_id == brand.business_unit_id,
            (func.lower(Brand.name) == name.lower()) | (Brand.slug == slug),
            Brand.id != brand.id,
        ).limit(1)
    )
    if clash.scalar_one_or_none() is not None:
        raise HTTPException(status_code=409, detail="a brand with this name already exists")

    brand.name = name
    brand.slug = slug
    await db.commit()
    await db.refresh(brand)

    return BrandResponse(id=brand.id, name=brand.name, slug=brand.slug)


@router.get("/applications", response_model=AdminApplicationListResponse)
async def list_applications(
    page: int = Query(1, ge=1),
    limit: int = Query(50, ge=1, le=100),
    form_id: Optional[str] = Query(None),
    status: Optional[str] = Query(None),
    date_from: Optional[date] = Query(None),
    date_to: Optional[date] = Query(None),
    search: Optional[str] = Query(None, max_length=100),
    db: AsyncSession = Depends(get_db),
):
    _, _, start, end = _resolve_metrics_period(None, date_from, date_to)
    # docs/API_CONTRACT.md: page, limit, form_id and status (E3) are wired; job_id and search come later.
    form_uuid = None
    if form_id is not None:
        try:
            form_uuid = uuid.UUID(form_id)
        except ValueError:
            raise HTTPException(status_code=422, detail="form_id must be a valid UUID")

    if status is not None and status not in APPLICATION_STATUS_VALUES:
        raise HTTPException(
            status_code=422,
            detail="status must be one of: " + ", ".join(APPLICATION_STATUS_VALUES),
        )

    count_query = select(func.count()).select_from(Application)
    status_counts_query = select(Application.status, func.count()).select_from(Application).group_by(Application.status)
    list_query = (
        select(Application, Applicant.first_name, Applicant.last_name, Job.title, Brand.name, Job.employee_classification, Job.job_type, BusinessUnit.name)
        .join(Applicant, Applicant.id == Application.applicant_id)
        .join(Job, Job.id == Application.job_id)
        .join(Brand, Brand.id == Job.brand_id)
        .outerjoin(BusinessUnit, BusinessUnit.id == Brand.business_unit_id)
    )
    if form_uuid is not None:
        count_query = count_query.join(Job, Job.id == Application.job_id).where(Job.form_id == form_uuid)
        list_query = list_query.where(Job.form_id == form_uuid)
        status_counts_query = status_counts_query.join(Job, Job.id == Application.job_id).where(Job.form_id == form_uuid)
    if status is not None:
        count_query = count_query.where(Application.status == status)
        list_query = list_query.where(Application.status == status)

    # Applications moved to Candidates are hidden here until the candidates row is deleted.
    not_candidate = ~select(Candidate.id).where(Candidate.application_id == Application.id).exists()
    count_query = count_query.where(not_candidate)
    list_query = list_query.where(not_candidate)
    status_counts_query = status_counts_query.where(not_candidate)

    period = []
    if start is not None:
        period.append(Application.created_at >= start)
    if end is not None:
        period.append(Application.created_at < end)
    if period:
        count_query = count_query.where(*period)
        list_query = list_query.where(*period)
        status_counts_query = status_counts_query.where(*period)

    term = (search or "").strip()
    if term:
        pattern = "%" + term.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"
        a, j = Applicant.__table__.alias(), Job.__table__.alias()
        matches = Application.applicant_id.in_(
            select(a.c.id).where(func.concat(a.c.first_name, " ", a.c.last_name).ilike(pattern, escape="\\"))
        ) | Application.job_id.in_(select(j.c.id).where(j.c.title.ilike(pattern, escape="\\")))
        count_query = count_query.where(matches)
        list_query = list_query.where(matches)
        status_counts_query = status_counts_query.where(matches)

    total_result = await db.execute(count_query)
    total = total_result.scalar_one()

    result = await db.execute(
        list_query
        .order_by(Application.created_at.desc().nulls_last(), Application.id)
        .offset((page - 1) * limit)
        .limit(limit)
    )

    rows = result.all()
    scores = await compute_application_scores(db, [r[0].id for r in rows])

    items = [
        AdminApplicationListItem(
            id=app_row.id,
            applicant_name=f"{first} {last}".strip(),
            job_title=title,
            brand_name=brand_name,
            business_unit_name=unit_name,
            employee_classification=classification,
            job_type=job_type,
            score=scores.get(app_row.id),
            status=app_row.status,
            has_hard_fail_flag=bool(app_row.has_hard_fail_flag),
            created_at=to_app_tz(app_row.created_at),
        )
        for app_row, first, last, title, brand_name, classification, job_type, unit_name in rows
    ]
    counts_rows = (await db.execute(status_counts_query)).all()
    status_counts = {s: 0 for s in APPLICATION_STATUS_VALUES}
    for st, n in counts_rows:
        if st in status_counts:
            status_counts[st] = n
    status_counts = {"ALL": sum(n for _, n in counts_rows), **status_counts}
    return AdminApplicationListResponse(data=items, total=total, status_counts=status_counts)


@router.get("/applications/{application_id}", response_model=AdminApplicationDetailResponse)
async def get_application_detail(
    application_id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
):
    # First slice (docs/API_CONTRACT.md): id, status, score, applicant fields, answers.
    row = (
        await db.execute(
            select(Application, Applicant, Job.title, Brand.name, Job.job_type, Job.employee_classification)
            .join(Applicant, Applicant.id == Application.applicant_id)
            .join(Job, Job.id == Application.job_id)
            .join(Brand, Brand.id == Job.brand_id)
            .where(Application.id == application_id)
        )
    ).first()
    if row is None:
        raise HTTPException(status_code=404, detail="application not found")
    application, applicant, job_title, brand_name, job_type, employee_classification = row

    age = None
    if applicant.date_of_birth is not None:
        today = datetime.now(APP_TIMEZONE).date()
        dob = applicant.date_of_birth
        age = today.year - dob.year - ((today.month, today.day) < (dob.month, dob.day))

    answer_rows = (
        await db.execute(
            select(Answer, JobQuestion)
            .join(JobQuestion, JobQuestion.id == Answer.job_question_id)
            .where(Answer.application_id == application_id)
            .order_by(JobQuestion.display_order, Answer.id)
        )
    ).all()

    answers = []
    for ans, q in answer_rows:
        value = ans.applicant_answer
        passed = answer_is_correct(q.question_type, q.correct_answer, ans.applicant_answer)
        if q.question_type == "MULTIPLE_CHOICE":
            for o in (q.options or []):
                if isinstance(o, dict) and str(o.get("id")) == value:
                    value = str(o.get("text", value))
                    break
        answers.append(
            AdminAnswerDetail(
                question=q.question_text,
                question_type=q.question_type,
                applicant_answer=value,
                is_passed=passed,
            )
        )

    score = (await compute_application_scores(db, [application.id])).get(application.id)

    # docs/API_CONTRACT.md, GET /applications/{application_id}, candidate field: null unless moved to candidates.
    candidate_row = await db.scalar(select(Candidate).where(Candidate.application_id == application.id))
    candidate_info = None
    if candidate_row is not None:
        candidate_info = AdminCandidateInfo(
            id=candidate_row.id,
            stage=candidate_row.stage,
            moved_at=to_app_tz(candidate_row.moved_at),
        )

    return AdminApplicationDetailResponse(
        id=application.id,
        applicant=AdminApplicantDetail(
            name=f"{applicant.first_name} {applicant.last_name}".strip(),
            email=applicant.email,
            phone=applicant.phone,
            gender=applicant.gender,
            address=applicant.address,
            age=age,
        ),
        job_title=job_title,
        brand_name=brand_name,
        job_type=job_type,
        employee_classification=employee_classification,
        created_at=to_app_tz(application.created_at) if application.created_at is not None else None,
        score=score,
        status=application.status,
        answers=answers,
        candidate=candidate_info,
    )


APPLICATION_STATUS_VALUES = ("NEW", "POOLING", "ENDORSED", "HIRED", "FAILED")


async def _set_application_status(db, application, new_status):
    # Sets the status and moves the status_counts counter (rule 18.3). The caller commits.
    old_status = application.status
    if old_status == new_status:
        return
    application.status = new_status
    application.is_manual_override = True
    application.overridden_at = datetime.now(timezone.utc)
    for status_key, step in ((old_status, -1), (new_status, 1)):
        if not status_key:
            continue
        row = await db.scalar(
            select(StatusCount)
            .where(StatusCount.job_id == application.job_id, StatusCount.status == status_key)
            .with_for_update()
        )
        if row:
            row.count = max(0, row.count + step)
        elif step > 0:
            db.add(StatusCount(job_id=application.job_id, status=status_key, count=1))


@router.patch("/applications/{application_id}/status")
async def update_application_status(
    application_id: uuid.UUID,
    payload: AdminStatusPatchRequest,
    db: AsyncSession = Depends(get_db),
):
    # docs/API_CONTRACT.md: manual status override, status_counts adjusted as an
    # increment/decrement pair in the same transaction (Rule 18.3: counter, never a recount).
    new_status = payload.status
    if new_status not in APPLICATION_STATUS_VALUES:
        raise HTTPException(
            status_code=422,
            detail="status must be one of: " + ", ".join(APPLICATION_STATUS_VALUES),
        )

    application = await db.get(Application, application_id)
    if application is None:
        raise HTTPException(status_code=404, detail="application not found")

    old_status = application.status

    if old_status == new_status:
        return {"message": "Status updated", "new_status": new_status}

    try:
        await _set_application_status(db, application, new_status)
        await db.commit()
    except Exception:
        await db.rollback()
        logging.getLogger(__name__).error(
            "Status update failed for application %s", application_id
        )
        raise HTTPException(status_code=500, detail="Database transaction failed")

    return {"message": "Status updated", "new_status": new_status}


# docs/API_CONTRACT.md, GET /api/v1/admin/candidates (list for the Candidates board).
def _candidate_joins(query):
    return (
        query
        .join(Application, Application.id == Candidate.application_id)
        .join(Applicant, Applicant.id == Application.applicant_id)
        .join(Job, Job.id == Application.job_id)
        .join(Brand, Brand.id == Job.brand_id)
    )


def _user_display_name(user):
    # One display-name rule for users in the candidates feature: full_name, else first + last, else email.
    # Works on a User or on a row that has these four attributes. docs/API_CONTRACT.md (ASSUMPTION, 2026-11-24).
    return (
        user.full_name
        or f"{user.first_name or ''} {user.last_name or ''}".strip()
        or user.email
    )


async def _candidate_tags(db, application_ids):
    # One query for a whole page of candidates; oldest tag first.
    rows = (
        await db.execute(
            select(CandidateTag.application_id, CandidateTag.id, CandidateTag.name)
            .where(CandidateTag.application_id.in_(application_ids))
            .order_by(CandidateTag.created_at, CandidateTag.id)
        )
    ).all()
    tags = {}
    for application_id, tag_id, name in rows:
        tags.setdefault(application_id, []).append(CandidateTagItem(id=tag_id, name=name))
    return tags


def _candidate_list_item(cand, first, last, title, brand_name, classification, job_type, assignee_user, score, locked_by_name=None, tags=None):
    # One place that turns a candidate row into the list/PATCH response item (assignee name fallback, timezone).
    assigned_to = None
    if assignee_user is not None:
        assigned_to = AdminCandidateAssignee(id=assignee_user.id, name=_user_display_name(assignee_user))
    return AdminCandidateListItem(
        id=cand.id,
        application_id=cand.application_id,
        applicant_name=f"{first} {last}".strip(),
        job_title=title,
        brand_name=brand_name,
        employee_classification=classification,
        job_type=job_type,
        score=score,
        stage=cand.stage,
        moved_at=to_app_tz(cand.moved_at),
        assigned_to=assigned_to,
        locked_at=to_app_tz(cand.locked_at) if cand.locked_at else None,
        locked_by_name=locked_by_name,
        tags=tags or [],
    )


@router.get("/candidates", response_model=AdminCandidateListResponse)
async def list_candidates(
    page: int = Query(1, ge=1),
    limit: int = Query(50, ge=1, le=100),
    search: Optional[str] = Query(None, max_length=100),
    stage: Optional[str] = Query(None),
    db: AsyncSession = Depends(get_db),
):
    if stage is not None and stage not in CANDIDATE_STAGE_VALUES:
        raise HTTPException(status_code=422, detail="stage must be one of: " + ", ".join(CANDIDATE_STAGE_VALUES))

    search_conditions = []
    term = (search or "").strip()
    if term:
        escaped = term.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
        pattern = "%" + escaped + "%"
        search_conditions.append(or_(
            Applicant.first_name.ilike(pattern, escape="\\"),
            Applicant.last_name.ilike(pattern, escape="\\"),
            func.concat(Applicant.first_name, " ", Applicant.last_name).ilike(pattern, escape="\\"),
            Job.title.ilike(pattern, escape="\\"),
            Brand.name.ilike(pattern, escape="\\"),
        ))
    list_conditions = list(search_conditions)
    if stage is not None:
        list_conditions.append(Candidate.stage == stage)

    count_query = _candidate_joins(select(func.count()).select_from(Candidate))
    if list_conditions:
        count_query = count_query.where(*list_conditions)
    total = (await db.execute(count_query)).scalar_one()

    stage_query = _candidate_joins(select(Candidate.stage, func.count()).select_from(Candidate))
    if search_conditions:
        stage_query = stage_query.where(*search_conditions)
    stage_rows = (await db.execute(stage_query.group_by(Candidate.stage))).all()
    stage_counts = {key: 0 for key in CANDIDATE_STAGE_VALUES}
    for stage_key, stage_count in stage_rows:
        stage_counts[stage_key] = stage_count

    assignee = aliased(User)
    list_query = _candidate_joins(
        select(
            Candidate, Applicant.first_name, Applicant.last_name, Job.title, Brand.name,
            Job.employee_classification, Job.job_type, assignee,
        ).select_from(Candidate)
    ).outerjoin(assignee, assignee.id == Candidate.assigned_to_id)
    if list_conditions:
        list_query = list_query.where(*list_conditions)
    rows = (
        await db.execute(
            list_query
            .order_by(Candidate.moved_at.desc(), Candidate.id)
            .offset((page - 1) * limit)
            .limit(limit)
        )
    ).all()

    scores = await compute_application_scores(db, [r[0].application_id for r in rows])
    lockers = await _user_names(db, [r[0].locked_by_id for r in rows])
    tags = await _candidate_tags(db, [r[0].application_id for r in rows])

    items = [
        _candidate_list_item(
            cand, first, last, title, brand_name, classification, job_type, assignee_user,
            scores.get(cand.application_id), lockers.get(cand.locked_by_id), tags.get(cand.application_id),
        )
        for cand, first, last, title, brand_name, classification, job_type, assignee_user in rows
    ]
    return AdminCandidateListResponse(data=items, total=total, stage_counts=stage_counts)


# docs/API_CONTRACT.md, POST /api/v1/admin/applications/{application_id}/candidate.
# Must match the database CHECK ck_candidates_stage (migration 030) and the board order in the contract.
CANDIDATE_STAGE_VALUES = (
    "initial_interview", "qualifiers_exam", "final_interview",
    "requirements", "background_check", "onboarding", "onboarded",
)


@router.post("/applications/{application_id}/candidate", response_model=CandidateMoveResponse, status_code=201)
async def move_application_to_candidate(
    application_id: uuid.UUID,
    response: Response,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    # Creates one candidates row per application (UNIQUE). A repeat or concurrent call creates nothing and
    # returns the existing row with created=false. applications.status and status_counts are NOT touched.
    application = await db.get(Application, application_id)
    if application is None:
        raise HTTPException(status_code=404, detail="application not found")

    existing = await db.scalar(select(Candidate).where(Candidate.application_id == application_id))
    created = False
    if existing is None:
        try:
            existing = Candidate(
                application_id=application_id,
                stage=CANDIDATE_STAGE_VALUES[0],
                moved_by_id=current_user.id,
            )
            db.add(existing)
            db.add(CandidateEvent(application_id=application_id, actor_id=current_user.id,
                                  event_type="moved_to_candidates", to_stage=existing.stage))
            await db.commit()
            await db.refresh(existing)
            created = True
        except IntegrityError:
            await db.rollback()
            existing = await db.scalar(select(Candidate).where(Candidate.application_id == application_id))
            if existing is None:
                logging.getLogger(__name__).error("Move to candidate failed for application %s", application_id)
                raise HTTPException(status_code=500, detail="Database transaction failed")
        except Exception:
            await db.rollback()
            logging.getLogger(__name__).error("Move to candidate failed for application %s", application_id)
            raise HTTPException(status_code=500, detail="Database transaction failed")

    if not created:
        response.status_code = 200
    return CandidateMoveResponse(
        id=existing.id,
        application_id=existing.application_id,
        stage=existing.stage,
        moved_at=to_app_tz(existing.moved_at),
        created=created,
    )


# docs/API_CONTRACT.md, GET /api/v1/admin/candidate-assignees (choices for the "Assigned To" dropdown).
@router.get("/candidate-assignees", response_model=CandidateAssigneeListResponse)
async def list_candidate_assignees(
    page: int = Query(1, ge=1),
    limit: int = Query(100, ge=1, le=200),
    db: AsyncSession = Depends(get_db),
):
    # Any signed-in role. Same "can sign in" rule as login and the Users tabs: is_active and not archived.
    # Only id, name fields, email (to build the name) and role are selected; no email is returned.
    active = [User.is_active.is_(True), User.archived_at.is_(None)]
    total = (await db.execute(select(func.count()).select_from(User).where(*active))).scalar_one()
    sort_name = func.lower(
        func.coalesce(
            func.nullif(User.full_name, ""),
            func.nullif(
                func.trim(func.concat(func.coalesce(User.first_name, ""), " ", func.coalesce(User.last_name, ""))),
                "",
            ),
            User.email,
        )
    )
    rows = (
        await db.execute(
            select(User.id, User.full_name, User.first_name, User.last_name, User.email, User.role)
            .where(*active)
            .order_by(sort_name, User.id)
            .offset((page - 1) * limit)
            .limit(limit)
        )
    ).all()
    return CandidateAssigneeListResponse(
        data=[CandidateAssigneeItem(id=r.id, name=_user_display_name(r), role=r.role) for r in rows],
        total=total,
    )


# docs/API_CONTRACT.md, PATCH /api/v1/admin/candidates/{candidate_id} (stage and/or assignee).
# docs/API_CONTRACT.md, GET /api/v1/admin/candidates/{candidate_id}/events.
def _event_item(event, user):
    return CandidateEventItem(
        id=event.id,
        event_type=event.event_type,
        from_stage=event.from_stage,
        to_stage=event.to_stage,
        actor_name=_user_display_name(user) if user is not None else None,
        created_at=to_app_tz(event.created_at),
        note_body=event.note_body,
    )


@router.get("/candidates/{candidate_id}/events", response_model=CandidateEventListResponse)
async def list_candidate_events(
    candidate_id: uuid.UUID,
    page: int = Query(1, ge=1),
    limit: int = Query(20, ge=1, le=100),
    db: AsyncSession = Depends(get_db),
):
    candidate = await db.get(Candidate, candidate_id)
    if candidate is None:
        raise HTTPException(status_code=404, detail="candidate not found")
    match = CandidateEvent.application_id == candidate.application_id
    total = await db.scalar(select(func.count()).select_from(CandidateEvent).where(match))
    rows = (await db.execute(
        select(CandidateEvent, User)
        .outerjoin(User, User.id == CandidateEvent.actor_id)
        .where(match)
        .order_by(CandidateEvent.created_at.desc(), CandidateEvent.id)
        .offset((page - 1) * limit)
        .limit(limit)
    )).all()
    items = [_event_item(event, user) for event, user in rows]
    move = (await db.execute(
        select(CandidateEvent, User)
        .outerjoin(User, User.id == CandidateEvent.actor_id)
        .where(match, CandidateEvent.event_type.in_(("moved_to_candidates", "stage_changed", "moved_back")))
        .order_by(CandidateEvent.created_at.desc(), CandidateEvent.id)
        .limit(1)
    )).first()
    last_move = _event_item(*move) if move else None
    return CandidateEventListResponse(data=items, total=total, last_move=last_move)

async def _user_names(db, user_ids):
    ids = [i for i in user_ids if i is not None]
    if not ids:
        return {}
    users = (await db.execute(select(User).where(User.id.in_(ids)))).scalars().all()
    return {u.id: _user_display_name(u) for u in users}


async def _candidate_response(db, candidate_id):
    assignee = aliased(User)
    row = (
        await db.execute(
            _candidate_joins(
                select(
                    Candidate, Applicant.first_name, Applicant.last_name, Job.title, Brand.name,
                    Job.employee_classification, Job.job_type, assignee,
                ).select_from(Candidate)
            )
            .outerjoin(assignee, assignee.id == Candidate.assigned_to_id)
            .where(Candidate.id == candidate_id),
            execution_options={"populate_existing": True},
        )
    ).first()
    if row is None:
        raise HTTPException(status_code=404, detail="candidate not found")
    cand, first, last, title, brand_name, classification, job_type, assignee_user = row
    scores = await compute_application_scores(db, [cand.application_id])
    lockers = await _user_names(db, [cand.locked_by_id])
    tags = await _candidate_tags(db, [cand.application_id])
    return _candidate_list_item(
        cand, first, last, title, brand_name, classification, job_type, assignee_user,
        scores.get(cand.application_id), lockers.get(cand.locked_by_id), tags.get(cand.application_id),
    )


# docs/API_CONTRACT.md, Candidate lock.
async def _set_lock(db, candidate_id, user, lock):
    candidate = await db.get(Candidate, candidate_id, with_for_update=True)
    if candidate is None:
        raise HTTPException(status_code=404, detail="candidate not found")
    if (candidate.locked_at is not None) != lock:
        candidate.locked_at = func.now() if lock else None
        candidate.locked_by_id = user.id if lock else None
        db.add(CandidateEvent(application_id=candidate.application_id, actor_id=user.id,
                              event_type="locked" if lock else "unlocked"))
        await db.commit()
    return await _candidate_response(db, candidate_id)


@router.post("/candidates/{candidate_id}/lock", response_model=AdminCandidateListItem)
async def lock_candidate(candidate_id: uuid.UUID, db: AsyncSession = Depends(get_db), current_user: User = Depends(get_current_user)):
    return await _set_lock(db, candidate_id, current_user, True)


@router.delete("/candidates/{candidate_id}/lock", response_model=AdminCandidateListItem, dependencies=[Depends(require_roles(ROLE_SUPERADMIN, ROLE_MANAGER))])
async def unlock_candidate(candidate_id: uuid.UUID, db: AsyncSession = Depends(get_db), current_user: User = Depends(get_current_user)):
    return await _set_lock(db, candidate_id, current_user, False)

# docs/API_CONTRACT.md, Candidate tags. Allowed while locked; not logged.
@router.post("/candidates/{candidate_id}/tags", response_model=CandidateTagItem, status_code=201)
async def add_candidate_tag(candidate_id: uuid.UUID, body: CandidateTagCreate, db: AsyncSession = Depends(get_db), current_user: User = Depends(get_current_user)):
    candidate = await db.get(Candidate, candidate_id)
    if candidate is None:
        raise HTTPException(status_code=404, detail="candidate not found")
    tag = CandidateTag(id=uuid.uuid4(), application_id=candidate.application_id, name=body.name,
                       created_by_id=current_user.id)
    item = CandidateTagItem(id=tag.id, name=tag.name)
    db.add(tag)
    try:
        await db.commit()
    except IntegrityError:
        await db.rollback()
        raise HTTPException(status_code=409, detail="tag already exists")
    return item


@router.delete("/candidates/{candidate_id}/tags/{tag_id}", status_code=status.HTTP_204_NO_CONTENT)
async def remove_candidate_tag(candidate_id: uuid.UUID, tag_id: uuid.UUID, db: AsyncSession = Depends(get_db)):
    candidate = await db.get(Candidate, candidate_id)
    if candidate is None:
        raise HTTPException(status_code=404, detail="candidate not found")
    tag = await db.get(CandidateTag, tag_id)
    if tag is None or tag.application_id != candidate.application_id:
        raise HTTPException(status_code=404, detail="tag not found")
    await db.delete(tag)
    await db.commit()

# docs/API_CONTRACT.md, Candidate notes. Add only; allowed while locked.
@router.get("/candidates/{candidate_id}/notes", response_model=CandidateNoteListResponse)
async def list_candidate_notes(
    candidate_id: uuid.UUID,
    page: int = Query(1, ge=1),
    limit: int = Query(20, ge=1, le=100),
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    candidate = await db.get(Candidate, candidate_id)
    if candidate is None:
        raise HTTPException(status_code=404, detail="candidate not found")
    match = CandidateNote.application_id == candidate.application_id
    total = (await db.execute(select(func.count()).select_from(CandidateNote).where(match))).scalar_one()
    notes = (
        await db.execute(
            select(CandidateNote).where(match)
            .order_by(CandidateNote.created_at.desc(), CandidateNote.id)
            .offset((page - 1) * limit)
            .limit(limit)
        )
    ).scalars().all()
    authors = await _user_names(db, [n.created_by_id for n in notes])
    data = [
        CandidateNoteItem(id=n.id, body=n.body, stage=n.stage, author_name=authors.get(n.created_by_id),
                          created_at=to_app_tz(n.created_at),
                          edited_at=to_app_tz(n.edited_at) if n.edited_at else None,
                          can_edit=n.created_by_id == current_user.id or current_user.role == ROLE_SUPERADMIN)
        for n in notes
    ]
    return CandidateNoteListResponse(data=data, total=total)


@router.post("/candidates/{candidate_id}/notes", response_model=CandidateNoteItem, status_code=201)
async def add_candidate_note(candidate_id: uuid.UUID, body: CandidateNoteCreate, db: AsyncSession = Depends(get_db), current_user: User = Depends(get_current_user)):
    candidate = await db.get(Candidate, candidate_id)
    if candidate is None:
        raise HTTPException(status_code=404, detail="candidate not found")
    if body.stage is not None and body.stage not in CANDIDATE_STAGE_VALUES:
        raise HTTPException(status_code=422, detail="unknown stage")
    note = CandidateNote(id=uuid.uuid4(), application_id=candidate.application_id, body=body.body, stage=body.stage,
                         created_by_id=current_user.id, created_at=datetime.now(timezone.utc))
    item = CandidateNoteItem(id=note.id, body=note.body, stage=note.stage, author_name=_user_display_name(current_user),
                             created_at=to_app_tz(note.created_at), can_edit=True)
    db.add(note)
    await db.commit()
    return item


async def _own_note(db, candidate_id, note_id, user):
    candidate = await db.get(Candidate, candidate_id)
    if candidate is None:
        raise HTTPException(status_code=404, detail="candidate not found")
    note = (await db.execute(
        select(CandidateNote)
        .where(CandidateNote.id == note_id, CandidateNote.application_id == candidate.application_id)
        .with_for_update()
    )).scalar_one_or_none()
    if note is None:
        raise HTTPException(status_code=404, detail="note not found")
    if note.created_by_id != user.id and user.role != ROLE_SUPERADMIN:
        raise HTTPException(status_code=403, detail="not your note")
    return note


@router.patch("/candidates/{candidate_id}/notes/{note_id}", response_model=CandidateNoteItem)
async def edit_candidate_note(candidate_id: uuid.UUID, note_id: uuid.UUID, body: CandidateNoteCreate, db: AsyncSession = Depends(get_db), current_user: User = Depends(get_current_user)):
    note = await _own_note(db, candidate_id, note_id, current_user)
    changed = body.body != note.body
    if changed:
        db.add(CandidateEvent(application_id=note.application_id, actor_id=current_user.id,
                              event_type="note_edited", note_body=note.body))
        note.body = body.body
        note.edited_at = datetime.now(timezone.utc)
    authors = await _user_names(db, [note.created_by_id])
    item = CandidateNoteItem(id=note.id, body=note.body, stage=note.stage, author_name=authors.get(note.created_by_id),
                             created_at=to_app_tz(note.created_at),
                             edited_at=to_app_tz(note.edited_at) if note.edited_at else None,
                             can_edit=True)
    if changed:
        await db.commit()
    return item


@router.delete("/candidates/{candidate_id}/notes/{note_id}", status_code=204)
async def delete_candidate_note(candidate_id: uuid.UUID, note_id: uuid.UUID, db: AsyncSession = Depends(get_db), current_user: User = Depends(get_current_user)):
    note = await _own_note(db, candidate_id, note_id, current_user)
    db.add(CandidateEvent(application_id=note.application_id, actor_id=current_user.id,
                          event_type="note_deleted", note_body=note.body))
    await db.delete(note)
    await db.commit()
    return Response(status_code=204)

@router.delete("/candidates/{candidate_id}", status_code=status.HTTP_204_NO_CONTENT)
async def remove_candidate(candidate_id: uuid.UUID, db: AsyncSession = Depends(get_db), current_user: User = Depends(get_current_user)):
    candidate = await db.scalar(select(Candidate).where(Candidate.id == candidate_id).with_for_update())
    if candidate is None:
        raise HTTPException(status_code=404, detail="candidate not found")
    if candidate.locked_at is not None:
        raise HTTPException(status_code=409, detail="candidate is locked")
    application = await db.get(Application, candidate.application_id, with_for_update=True)
    if application.status == "HIRED":
        await _set_application_status(db, application, "NEW")
    db.add(CandidateEvent(application_id=candidate.application_id, actor_id=current_user.id,
                          event_type="moved_back", from_stage=candidate.stage))
    await db.delete(candidate)
    await db.commit()

@router.patch("/candidates/{candidate_id}", response_model=AdminCandidateListItem)
async def update_candidate_stage(
    candidate_id: uuid.UUID,
    body: CandidateStageUpdate,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    sent = body.model_fields_set
    if "stage" not in sent and "assigned_to_id" not in sent:
        raise HTTPException(status_code=422, detail="send at least one of: stage, assigned_to_id")
    if "stage" in sent and body.stage not in CANDIDATE_STAGE_VALUES:
        raise HTTPException(status_code=422, detail="stage must be one of: " + ", ".join(CANDIDATE_STAGE_VALUES))

    candidate = await db.get(Candidate, candidate_id, with_for_update=True)
    if candidate is None:
        raise HTTPException(status_code=404, detail="candidate not found")
    if candidate.locked_at is not None:
        raise HTTPException(status_code=409, detail="candidate is locked")

    # The assignee (when one is set, not when cleared) must be an active, non-archived user. Checked before any
    # write so a bad assignee never leaves a half-applied change.
    if "assigned_to_id" in sent and body.assigned_to_id is not None:
        assignee_ok = await db.scalar(
            select(User.id).where(
                User.id == body.assigned_to_id, User.is_active.is_(True), User.archived_at.is_(None)
            )
        )
        if assignee_ok is None:
            raise HTTPException(status_code=422, detail="assigned_to_id must be an active user")

    # Moving forward needs every active item of the current stage ticked. Checked before any write.
    if "stage" in sent and candidate.stage != body.stage:
        order = list(CANDIDATE_STAGE_VALUES)
        if order.index(body.stage) > order.index(candidate.stage):
            unfinished = await db.scalar(
                select(CandidateChecklistItem.id)
                .outerjoin(CandidateChecklistTick,
                           (CandidateChecklistTick.item_id == CandidateChecklistItem.id)
                           & (CandidateChecklistTick.application_id == candidate.application_id))
                .where(CandidateChecklistItem.stage == candidate.stage,
                       CandidateChecklistItem.is_active.is_(True),
                       CandidateChecklistTick.item_id.is_(None))
                .limit(1)
            )
            if unfinished is not None:
                raise HTTPException(status_code=409, detail="stage checklist is not finished")

    # A field equal to the stored value changes nothing. Only a real stage change touches stage_changed_at; an
    # assignee-only change leaves it alone. Only moving into or out of onboarded changes applications.status. One commit.
    changed = False
    if "stage" in sent and candidate.stage != body.stage:
        if "onboarded" in (candidate.stage, body.stage):
            application = await db.get(Application, candidate.application_id, with_for_update=True)
            await _set_application_status(db, application, "HIRED" if body.stage == "onboarded" else "NEW")
        db.add(CandidateEvent(application_id=candidate.application_id, actor_id=current_user.id,
                              event_type="stage_changed", from_stage=candidate.stage, to_stage=body.stage))
        candidate.stage = body.stage
        candidate.stage_changed_at = func.now()
        changed = True
    if "assigned_to_id" in sent and candidate.assigned_to_id != body.assigned_to_id:
        candidate.assigned_to_id = body.assigned_to_id
        changed = True
    if changed:
        try:
            await db.commit()
        except Exception:
            await db.rollback()
            logging.getLogger(__name__).error("Candidate update failed for candidate %s", candidate_id)
            raise HTTPException(status_code=500, detail="Database transaction failed")

    return await _candidate_response(db, candidate_id)


@router.get("/applications/{application_id}/resume")
async def get_application_resume(
    application_id: uuid.UUID,
    download: bool = Query(False),
    db: AsyncSession = Depends(get_db),
):
    # docs/API_CONTRACT.md: GET /api/v1/admin/applications/{application_id}/resume
    row = (
        await db.execute(
            select(Application.resume_path, Applicant.first_name, Applicant.last_name, Job.title)
            .join(Applicant, Applicant.id == Application.applicant_id)
            .join(Job, Job.id == Application.job_id)
            .where(Application.id == application_id)
        )
    ).first()
    if row is None:
        raise HTTPException(status_code=404, detail="application not found")
    resume_path, first_name, last_name, job_title = row

    storage_root = Path(os.environ.get("RESUME_STORAGE_PATH", "/data/resumes")).resolve()
    file_path = Path(resume_path).resolve()
    if storage_root not in file_path.parents or not file_path.is_file():
        logger.warning("resume file missing or outside storage root for application %s", application_id)
        raise HTTPException(status_code=404, detail="resume file not found")

    # Filename contract (docs/API_CONTRACT.md): "First Last - Job", capped at 100 chars before .pdf.
    base = f"{first_name or ''} {last_name or ''} - {job_title or ''}"
    base = re.sub(r'[\x00-\x1f\x7f"\\/]', '_', base).strip()[:100].strip() or "resume"
    ascii_name = re.sub(r'[^A-Za-z0-9._ -]', '_', base) + ".pdf"
    utf8_name = quote(base + ".pdf", safe="")
    disposition = "attachment" if download else "inline"
    return FileResponse(
        str(file_path),
        media_type="application/pdf",
        headers={
            "Content-Disposition": f'{disposition}; filename="{ascii_name}"; filename*=UTF-8\'\'{utf8_name}',
            "Cache-Control": "no-store",
            "X-Content-Type-Options": "nosniff",
        },
    )


@router.get("/brands/{brand_id}/jobs", response_model=BrandJobsResponse)
async def list_brand_jobs(
    brand_id: uuid.UUID,
    page: int = Query(1, ge=1),
    limit: int = Query(50, ge=1, le=100),
    q: Optional[str] = Query(None, max_length=JOB_SEARCH_MAX_LENGTH),
    db: AsyncSession = Depends(get_db),
):
    brand = await db.get(Brand, brand_id)
    if brand is None:
        raise HTTPException(status_code=404, detail="brand not found")

    flt = [Job.brand_id == brand_id, Job.archived_at.is_(None)]
    term = (q or "").strip()
    if term:
        # is_local=true: applies to this transaction only (already open from db.get above),
        # so it covers the count and select below and cannot leak to another pooled request.
        await db.execute(
            select(func.set_config("pg_trgm.word_similarity_threshold", str(JOB_SEARCH_SIMILARITY_THRESHOLD), True))
        )
        escaped = term.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
        flt.append(
            or_(
                Job.title.ilike("%" + escaped + "%", escape="\\"),
                literal(term).op("<%")(Job.title),
            )
        )

    total_result = await db.execute(
        select(func.count()).select_from(Job).where(*flt)
    )
    total = total_result.scalar_one()

    result = await db.execute(
        select(Job, Form.name)
        .outerjoin(Form, Form.id == Job.form_id)
        .where(*flt)
        .order_by(Job.created_at.desc().nulls_last(), Job.id)
        .offset((page - 1) * limit)
        .limit(limit)
    )
    rows = result.all()

    items = [
        BrandJobItem(
            id=j.id,
            title=j.title,
            is_active=bool(j.is_active),
            created_at=to_app_tz(j.created_at),
            form_name=form_name,
        )
        for j, form_name in rows
    ]
    return BrandJobsResponse(data=items, total=total)


@router.post("/forms", response_model=FormResponse, status_code=status.HTTP_201_CREATED)
async def create_form(payload: FormCreateRequest, db: AsyncSession = Depends(get_db)):
    name = payload.name.strip()
    if not name:
        raise HTTPException(status_code=422, detail="name must not be empty")

    slug = _slugify(name)
    existing = await db.execute(select(Form).where(Form.slug == slug))
    if existing.scalar_one_or_none():
        raise HTTPException(status_code=409, detail="slug already taken")

    form = Form(name=name, slug=slug)
    db.add(form)
    await db.commit()
    await db.refresh(form)

    return FormResponse(id=form.id, slug=form.slug, name=form.name)


@router.patch("/forms/{form_id}", response_model=FormResponse)
async def rename_form(form_id: str, payload: FormCreateRequest, db: AsyncSession = Depends(get_db)):
    try:
        form_uuid = uuid.UUID(form_id)
    except ValueError:
        raise HTTPException(status_code=422, detail="form_id must be a valid UUID")

    name = payload.name.strip()
    if not name:
        raise HTTPException(status_code=422, detail="name must not be empty")
    slug = _slugify(name)
    if not slug:
        raise HTTPException(status_code=422, detail="name must contain letters or numbers")

    result = await db.execute(select(Form).where(Form.id == form_uuid))
    form = result.scalar_one_or_none()
    if form is None:
        raise HTTPException(status_code=404, detail="form not found")
    if form.archived_at is not None:
        raise HTTPException(status_code=409, detail="form is archived and read-only")

    clash = await db.execute(
        select(Form.id).where(Form.slug == slug, Form.id != form_uuid)
    )
    if clash.scalar_one_or_none() is not None:
        raise HTTPException(status_code=409, detail="slug already taken")

    form.name = name
    form.slug = slug
    await db.commit()
    await db.refresh(form)

    return FormResponse(id=form.id, slug=form.slug, name=form.name)


@router.post("/forms/{form_id}/archive", response_model=FormArchiveResponse, dependencies=[Depends(require_roles(ROLE_SUPERADMIN, ROLE_MANAGER))])
async def archive_form(form_id: str, db: AsyncSession = Depends(get_db)):
    try:
        form_uuid = uuid.UUID(form_id)
    except ValueError:
        raise HTTPException(status_code=422, detail="form_id must be a valid UUID")

    result = await db.execute(select(Form).where(Form.id == form_uuid))
    form = result.scalar_one_or_none()
    if form is None:
        raise HTTPException(status_code=404, detail="form not found")
    if form.archived_at is not None:
        raise HTTPException(status_code=409, detail="form is already archived")

    job_count_result = await db.execute(
        select(func.count()).select_from(Job).where(Job.form_id == form_uuid)
    )
    job_count = job_count_result.scalar_one()
    if job_count > 0:
        raise HTTPException(
            status_code=409,
            detail=f"{job_count} job(s) still use this form; detach them first",
        )

    form.archived_at = datetime.now(timezone.utc)
    await db.commit()
    await db.refresh(form)

    return FormArchiveResponse(
        id=form.id, slug=form.slug, name=form.name, archived_at=form.archived_at
    )


@router.get("/forms", response_model=FormListResponse)
async def list_forms(
    archived: bool = Query(False),
    page: int = Query(1, ge=1),
    limit: int = Query(20, ge=1, le=100),
    db: AsyncSession = Depends(get_db),
):
    if archived:
        flt = Form.archived_at.is_not(None)
        order = Form.archived_at.desc()
    else:
        flt = Form.archived_at.is_(None)
        order = Form.created_at.asc()

    total_result = await db.execute(select(func.count()).select_from(Form).where(flt))
    total = total_result.scalar_one()

    result = await db.execute(
        select(Form).where(flt).order_by(order).offset((page - 1) * limit).limit(limit)
    )
    forms = result.scalars().all()

    counts = {}
    if forms:
        count_result = await db.execute(
            select(Job.form_id, func.count())
            .where(Job.form_id.in_([f.id for f in forms]))
            .group_by(Job.form_id)
        )
        counts = {form_id: n for form_id, n in count_result.all()}

    items = [
        FormListItem(
            id=f.id,
            slug=f.slug,
            name=f.name,
            job_count=counts.get(f.id, 0),
            archived_at=f.archived_at,
        )
        for f in forms
    ]
    return FormListResponse(data=items, total=total)


@router.get("/forms/{form_id}", response_model=FormDetailResponse)
async def get_form_detail(form_id: str, db: AsyncSession = Depends(get_db)):
    try:
        form_uuid = uuid.UUID(form_id)
    except ValueError:
        raise HTTPException(status_code=422, detail="form_id must be a valid UUID")

    result = await db.execute(select(Form).where(Form.id == form_uuid))
    form = result.scalar_one_or_none()
    if form is None:
        raise HTTPException(status_code=404, detail="form not found")

    jobs_result = await db.execute(
        select(Job, Brand.name)
        .join(Brand, Job.brand_id == Brand.id)
        .where(Job.form_id == form_uuid)
    )
    jobs = [
        JobSummaryItem(id=j.id, slug=j.slug, title=j.title, brand_name=brand_name)
        for j, brand_name in jobs_result.all()
    ]

    questions_result = await db.execute(
        select(JobQuestion)
        .where(JobQuestion.form_id == form_uuid)
        .order_by(JobQuestion.display_order)
    )
    questions = [
        QuestionResponse(
            id=q.id,
            display_order=q.display_order,
            question_type=q.question_type,
            question_text=q.question_text,
            options=q.options,
            is_hard_requirement=q.is_hard_requirement,
            answer_points=[],  # answer_points table does not exist yet (SCHEMA.md held migration)
            correct_answer=q.correct_answer,
        )
        for q in questions_result.scalars().all()
    ]

    return FormDetailResponse(id=form.id, slug=form.slug, name=form.name, jobs=jobs, questions=questions)


@router.put("/forms/{form_id}/jobs/{job_id}")
async def attach_job_to_form(form_id: str, job_id: str, db: AsyncSession = Depends(get_db)):
    try:
        form_uuid = uuid.UUID(form_id)
    except ValueError:
        raise HTTPException(status_code=422, detail="form_id must be a valid UUID")
    try:
        job_uuid = uuid.UUID(job_id)
    except ValueError:
        raise HTTPException(status_code=422, detail="job_id must be a valid UUID")

    form = await db.scalar(select(Form).where(Form.id == form_uuid))
    if form is None:
        raise HTTPException(status_code=404, detail="form not found")

    job = await db.scalar(select(Job).where(Job.id == job_uuid).with_for_update())
    if job is None:
        raise HTTPException(status_code=404, detail="job not found")

    if job.archived_at is not None:
        raise HTTPException(status_code=409, detail="job is archived")

    if job.form_id == form_uuid:
        return {"message": "Job attached"}

    if job.form_id is not None:
        current_name = await db.scalar(select(Form.name).where(Form.id == job.form_id))
        raise HTTPException(status_code=409, detail=f'job already uses the form "{current_name}"; detach it first')

    if form.archived_at is not None:
        raise HTTPException(status_code=409, detail="form is archived")

    job.form_id = form_uuid
    await db.commit()
    return {"message": "Job attached"}


@router.delete("/forms/{form_id}/jobs/{job_id}", status_code=status.HTTP_204_NO_CONTENT)
async def detach_job_from_form(form_id: str, job_id: str, db: AsyncSession = Depends(get_db)):
    try:
        form_uuid = uuid.UUID(form_id)
    except ValueError:
        raise HTTPException(status_code=422, detail="form_id must be a valid UUID")
    try:
        job_uuid = uuid.UUID(job_id)
    except ValueError:
        raise HTTPException(status_code=422, detail="job_id must be a valid UUID")

    form = await db.scalar(select(Form).where(Form.id == form_uuid))
    if form is None:
        raise HTTPException(status_code=404, detail="form not found")

    job = await db.scalar(select(Job).where(Job.id == job_uuid).with_for_update())
    if job is None:
        raise HTTPException(status_code=404, detail="job not found")

    if job.form_id != form_uuid:
        raise HTTPException(status_code=404, detail="job does not use this form")

    app_check = await db.execute(
        select(Application.id).where(Application.job_id == job_uuid).limit(1)
    )
    if app_check.scalar_one_or_none() is not None:
        raise HTTPException(status_code=409, detail="job already has applications")

    job.form_id = None
    await db.commit()
    return None


QUESTION_TYPES = {"YES_NO", "MULTIPLE_CHOICE", "OPEN_ENDED"}


@router.post("/forms/{form_id}/questions", response_model=QuestionResponse, status_code=status.HTTP_201_CREATED)
async def create_question(form_id: str, payload: QuestionCreateRequest, db: AsyncSession = Depends(get_db)):
    try:
        form_uuid = uuid.UUID(form_id)
    except ValueError:
        raise HTTPException(status_code=422, detail="form_id must be a valid UUID")

    text = payload.question_text.strip()
    if not text:
        raise HTTPException(status_code=422, detail="question_text must not be empty")

    qtype = payload.question_type
    if qtype not in QUESTION_TYPES:
        raise HTTPException(status_code=422, detail="question_type must be YES_NO, MULTIPLE_CHOICE or OPEN_ENDED")

    options = None
    if payload.options is not None:
        options = [o.strip() for o in payload.options]
        if any(not o for o in options):
            raise HTTPException(status_code=422, detail="option labels must not be empty")

    if qtype == "YES_NO":
        if options is not None:
            if len(options) != 2:
                raise HTTPException(status_code=422, detail="YES_NO options must be exactly 2 labels")
            if options[0].lower() == options[1].lower():
                raise HTTPException(status_code=422, detail="the two YES_NO labels must be different")
    elif qtype == "MULTIPLE_CHOICE":
        if options is None or len(options) < 3:
            raise HTTPException(status_code=422, detail="MULTIPLE_CHOICE requires at least 3 options")
        if len(set(o.lower() for o in options)) != len(options):
            raise HTTPException(status_code=422, detail="MULTIPLE_CHOICE options must be distinct")
    else:
        if options is not None:
            raise HTTPException(status_code=422, detail="OPEN_ENDED takes no options")

    if payload.answer_points:
        raise HTTPException(status_code=422, detail="answer points are not supported yet")
    if payload.is_hard_requirement:
        raise HTTPException(status_code=422, detail="is_hard_requirement needs answer points, which are not supported yet")

    # Per-form answer key (docs/API_CONTRACT.md, POST /forms/{form_id}/questions, decided 2026-11-07).
    # YES_NO: "YES" or "NO". MULTIPLE_CHOICE: zero-based positions into the options sent in this request,
    # converted below to the option ids the server generates. OPEN_ENDED: no key.
    stored_key = None
    key_positions = None
    ca = payload.correct_answer
    if ca is not None:
        if qtype == "YES_NO":
            if not isinstance(ca, str) or ca not in ("YES", "NO"):
                raise HTTPException(status_code=422, detail="correct_answer for YES_NO must be YES or NO")
            stored_key = ca
        elif qtype == "MULTIPLE_CHOICE":
            if not isinstance(ca, list) or len(ca) == 0 or any(isinstance(i, bool) or not isinstance(i, int) for i in ca):
                raise HTTPException(status_code=422, detail="correct_answer for MULTIPLE_CHOICE must be a non-empty list of option positions")
            if len(set(ca)) != len(ca):
                raise HTTPException(status_code=422, detail="correct_answer positions must be distinct")
            if any(i < 0 or i >= len(options) for i in ca):
                raise HTTPException(status_code=422, detail="correct_answer position is out of range")
            key_positions = list(ca)
        else:
            raise HTTPException(status_code=422, detail="OPEN_ENDED takes no correct_answer")

    result = await db.execute(select(Form).where(Form.id == form_uuid))
    form = result.scalar_one_or_none()
    if form is None:
        raise HTTPException(status_code=404, detail="form not found")
    if form.archived_at is not None:
        raise HTTPException(status_code=409, detail="form is archived and read-only")

    max_result = await db.execute(
        select(func.coalesce(func.max(JobQuestion.display_order), 0)).where(JobQuestion.form_id == form_uuid)
    )
    next_order = max_result.scalar_one() + 1

    stored_options = options
    if qtype == "MULTIPLE_CHOICE" and options is not None:
        stored_options = [{"id": uuid.uuid4().hex, "text": o} for o in options]
        if key_positions is not None:
            stored_key = [stored_options[i]["id"] for i in key_positions]

    question = JobQuestion(
        form_id=form_uuid,
        question_type=qtype,
        question_text=text,
        options=stored_options,
        is_hard_requirement=False,
        display_order=next_order,
        correct_answer=stored_key,
    )
    db.add(question)
    await db.commit()
    await db.refresh(question)

    return QuestionResponse(
        id=question.id,
        display_order=question.display_order,
        question_type=question.question_type,
        question_text=question.question_text,
        options=question.options,
        is_hard_requirement=bool(question.is_hard_requirement),
        answer_points=[],
        correct_answer=question.correct_answer,
    )


@router.patch("/forms/{form_id}/questions/{question_id}", response_model=QuestionResponse)
async def update_question(form_id: str, question_id: str, payload: QuestionUpdateRequest, db: AsyncSession = Depends(get_db)):
    try:
        form_uuid = uuid.UUID(form_id)
        question_uuid = uuid.UUID(question_id)
    except ValueError:
        raise HTTPException(status_code=422, detail="form_id and question_id must be valid UUIDs")

    result = await db.execute(select(Form).where(Form.id == form_uuid))
    form = result.scalar_one_or_none()
    if form is None:
        raise HTTPException(status_code=404, detail="form not found")
    if form.archived_at is not None:
        raise HTTPException(status_code=409, detail="form is archived and read-only")

    q_result = await db.execute(
        select(JobQuestion).where(JobQuestion.id == question_uuid, JobQuestion.form_id == form_uuid)
    )
    question = q_result.scalar_one_or_none()
    if question is None:
        raise HTTPException(status_code=404, detail="question not found")

    if payload.answer_points:
        raise HTTPException(status_code=422, detail="answer points are not supported yet")
    if payload.is_hard_requirement:
        raise HTTPException(status_code=422, detail="is_hard_requirement needs answer points, which are not supported yet")

    if payload.question_text is not None:
        text = payload.question_text.strip()
        if not text:
            raise HTTPException(status_code=422, detail="question_text must not be empty")
        question.question_text = text

    old_option_ids = {o["id"] for o in (question.options or []) if isinstance(o, dict)}

    if payload.options is not None:
        qtype = question.question_type
        if qtype == "YES_NO":
            options = [o.strip() for o in payload.options]
            if any(not o for o in options):
                raise HTTPException(status_code=422, detail="option labels must not be empty")
            if len(options) != 2:
                raise HTTPException(status_code=422, detail="YES_NO options must be exactly 2 labels")
            if options[0].lower() == options[1].lower():
                raise HTTPException(status_code=422, detail="the two YES_NO labels must be different")
            question.options = options
        elif qtype == "MULTIPLE_CHOICE":
            existing_ids = {o["id"] for o in (question.options or [])}
            new_options = []
            seen_ids = set()
            for item in payload.options:
                if not isinstance(item, dict) or "text" not in item:
                    raise HTTPException(status_code=422, detail="MULTIPLE_CHOICE options must be objects with a text field")
                opt_text = str(item["text"]).strip()
                if not opt_text:
                    raise HTTPException(status_code=422, detail="option labels must not be empty")
                opt_id = item.get("id")
                if opt_id is not None:
                    opt_id = str(opt_id)
                    if opt_id not in existing_ids:
                        raise HTTPException(status_code=422, detail=f"unknown option id: {opt_id}")
                    if opt_id in seen_ids:
                        raise HTTPException(status_code=422, detail=f"duplicate option id in request: {opt_id}")
                    seen_ids.add(opt_id)
                else:
                    opt_id = uuid.uuid4().hex
                new_options.append({"id": opt_id, "text": opt_text})
            if len(new_options) < 3:
                raise HTTPException(status_code=422, detail="MULTIPLE_CHOICE requires at least 3 options")
            if len(set(o["text"].lower() for o in new_options)) != len(new_options):
                raise HTTPException(status_code=422, detail="MULTIPLE_CHOICE options must be distinct")
            # NOTE: once the answer_points table exists, any answer_points rows referencing an
            # option id removed here (present in existing_ids but not in new_options) must be
            # deleted in the same transaction. Dormant for now -- answer_points is not live yet.
            question.options = new_options
        else:
            raise HTTPException(status_code=422, detail="OPEN_ENDED takes no options")

    # Per-form answer key (docs/API_CONTRACT.md, PATCH /forms/{form_id}/questions/{question_id}, decided 2026-11-07).
    # Field omitted: key unchanged, except ids of options removed in this request are dropped from a MULTIPLE_CHOICE key.
    # Field sent as null: key cleared. MULTIPLE_CHOICE keys here are option ids (not positions) of options that
    # already exist and still exist after this request; a new option cannot be keyed in the same request.
    final_ids = {o["id"] for o in (question.options or []) if isinstance(o, dict)}
    if "correct_answer" in payload.model_fields_set:
        ca = payload.correct_answer
        if ca is None:
            question.correct_answer = None
        elif question.question_type == "YES_NO":
            if not isinstance(ca, str) or ca not in ("YES", "NO"):
                raise HTTPException(status_code=422, detail="correct_answer for YES_NO must be YES or NO")
            question.correct_answer = ca
        elif question.question_type == "MULTIPLE_CHOICE":
            if not isinstance(ca, list) or len(ca) == 0 or any(not isinstance(i, str) for i in ca):
                raise HTTPException(status_code=422, detail="correct_answer for MULTIPLE_CHOICE must be a non-empty list of option ids")
            if len(set(ca)) != len(ca):
                raise HTTPException(status_code=422, detail="correct_answer option ids must be distinct")
            if any(i not in old_option_ids or i not in final_ids for i in ca):
                raise HTTPException(status_code=422, detail="correct_answer has an unknown option id (save new options first, then the key)")
            question.correct_answer = list(ca)
        else:
            raise HTTPException(status_code=422, detail="OPEN_ENDED takes no correct_answer")
    elif question.question_type == "MULTIPLE_CHOICE" and isinstance(question.correct_answer, list):
        kept = [i for i in question.correct_answer if i in final_ids]
        if len(kept) != len(question.correct_answer):
            question.correct_answer = kept or None

    await db.commit()
    await db.refresh(question)

    return QuestionResponse(
        id=question.id,
        display_order=question.display_order,
        question_type=question.question_type,
        question_text=question.question_text,
        options=question.options,
        is_hard_requirement=bool(question.is_hard_requirement),
        answer_points=[],
        correct_answer=question.correct_answer,
    )


@router.post("/forms/{form_id}/questions/reorder")
async def reorder_questions(form_id: str, body: QuestionReorderRequest, db: AsyncSession = Depends(get_db)):
    try:
        form_uuid = uuid.UUID(form_id)
    except ValueError:
        raise HTTPException(status_code=422, detail="form_id must be a valid UUID")

    result = await db.execute(select(Form).where(Form.id == form_uuid).with_for_update())
    form = result.scalar_one_or_none()
    if form is None:
        raise HTTPException(status_code=404, detail="form not found")
    if form.archived_at is not None:
        raise HTTPException(status_code=409, detail="form is archived and read-only")

    current_ids = (await db.execute(select(JobQuestion.id).where(JobQuestion.form_id == form_uuid))).scalars().all()
    if len(body.ordered_ids) != len(current_ids) or set(body.ordered_ids) != set(current_ids):
        raise HTTPException(status_code=422, detail="ordered_ids must list every question of this form exactly once")

    for position, question_id in enumerate(body.ordered_ids, start=1):
        await db.execute(
            update(JobQuestion)
            .where(JobQuestion.id == question_id, JobQuestion.form_id == form_uuid)
            .values(display_order=position)
        )
    await db.commit()
    return {"message": "Order updated"}


@router.delete("/forms/{form_id}/questions/{question_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_question(form_id: str, question_id: str, db: AsyncSession = Depends(get_db)):
    try:
        form_uuid = uuid.UUID(form_id)
        question_uuid = uuid.UUID(question_id)
    except ValueError:
        raise HTTPException(status_code=422, detail="form_id and question_id must be valid UUIDs")

    result = await db.execute(select(Form).where(Form.id == form_uuid))
    form = result.scalar_one_or_none()
    if form is None:
        raise HTTPException(status_code=404, detail="form not found")
    if form.archived_at is not None:
        raise HTTPException(status_code=409, detail="form is archived and read-only")

    q_result = await db.execute(
        select(JobQuestion).where(JobQuestion.id == question_uuid, JobQuestion.form_id == form_uuid)
    )
    question = q_result.scalar_one_or_none()
    if question is None:
        raise HTTPException(status_code=404, detail="question not found")

    answer_check = await db.execute(
        select(Answer.id).where(Answer.job_question_id == question_uuid).limit(1)
    )
    if answer_check.scalar_one_or_none() is not None:
        raise HTTPException(status_code=409, detail="question already has applicant answers")

    await db.delete(question)
    await db.commit()
    return None


async def _stalled_summary(db, days):
    cutoff = datetime.now(timezone.utc) - timedelta(days=days)
    count = (await db.execute(
        select(func.count()).select_from(Candidate)
        .where(Candidate.stage != "onboarded", Candidate.stage_changed_at <= cutoff)
    )).scalar_one()
    return StalledCandidatesResponse(days=days, count=count)


@router.get("/stalled-candidates", response_model=StalledCandidatesResponse)
async def get_stalled_candidates(response: Response, db: AsyncSession = Depends(get_db)):
    days = (await db.execute(select(HiringSetting.stalled_days).where(HiringSetting.id == 1))).scalar_one()
    response.headers["Cache-Control"] = "no-store"
    return await _stalled_summary(db, days)


@router.put("/stalled-candidates/days", response_model=StalledCandidatesResponse)
async def update_stalled_days(
    payload: StalledDaysUpdate,
    response: Response,
    admin: User = Depends(require_roles(ROLE_SUPERADMIN, ROLE_MANAGER)),
    db: AsyncSession = Depends(get_db),
):
    await db.execute(
        update(HiringSetting).where(HiringSetting.id == 1)
        .values(stalled_days=payload.days, updated_at=datetime.now(timezone.utc), updated_by_id=admin.id)
    )
    await db.commit()
    response.headers["Cache-Control"] = "no-store"
    return await _stalled_summary(db, payload.days)


@router.get("/hiring-pipeline", response_model=HiringPipelineResponse)
async def get_hiring_pipeline(
    response: Response,
    date_from: Optional[date] = Query(None),
    date_to: Optional[date] = Query(None),
    db: AsyncSession = Depends(get_db),
):
    _, _, start, end = _resolve_metrics_period(None, date_from, date_to)
    # Cumulative funnel over all applications (docs/API_CONTRACT.md). candidates.application_id is unique, so the join adds no rows.
    hired = Application.status == "HIRED"
    row = (await db.execute(
        select(
            func.count().label("applied"),
            func.count().filter(or_(Candidate.id.is_not(None), hired)).label("candidate"),
            func.count().filter(hired).label("hired"),
            func.count().filter(Application.status == "POOLING").label("pooled"),
            func.count().filter(Application.status == "FAILED").label("failed"),
        )
        .select_from(Application)
        .outerjoin(Candidate, Candidate.application_id == Application.id)
        .where(*_applied_between(start, end))
    )).one()
    response.headers["Cache-Control"] = "no-store"
    return HiringPipelineResponse(**row._mapping)


@router.get("/hiring-positions", response_model=HiringPositionsResponse)
async def get_hiring_positions(
    response: Response,
    limit: int = Query(4, ge=1, le=50),
    date_from: Optional[date] = Query(None),
    date_to: Optional[date] = Query(None),
    db: AsyncSession = Depends(get_db),
):
    # The date range applies to the MRF submitted date and changes only units and unassigned_mrfs.
    _, _, start, end = _resolve_metrics_period(None, date_from, date_to)
    submitted = []
    if start is not None:
        submitted.append(MrfRequest.created_at >= start)
    if end is not None:
        submitted.append(MrfRequest.created_at < end)
    # Open positions and Positions filled by unit (docs/API_CONTRACT.md). Hired = Application.status HIRED, as in the Pipeline.
    hired = (
        select(Job.mrf_request_id.label("mrf_id"), func.count().label("hired"))
        .join(Application, Application.job_id == Job.id)
        .where(Application.status == "HIRED", Job.mrf_request_id.is_not(None))
        .group_by(Job.mrf_request_id)
        .subquery()
    )
    # LEAST ignores NULL, so a request with no headcount is not capped.
    filled = func.least(func.coalesce(hired.c.hired, 0), MrfRequest.headcount)

    open_jobs = (
        Job.is_active.is_(True),
        Job.archived_at.is_(None),
        MrfRequest.status.in_(MRF_REQUEST_LINKABLE_STATUSES),
    )
    total = (await db.execute(
        select(func.count()).select_from(Job).join(MrfRequest, MrfRequest.id == Job.mrf_request_id).where(*open_jobs)
    )).scalar_one()
    rows = (await db.execute(
        select(
            Job.id, Job.brand_id, Job.title, Brand.name.label("brand_name"), Job.created_at,
            MrfRequest.headcount, filled.label("filled"), User.full_name,
        )
        .select_from(Job)
        .join(Brand, Brand.id == Job.brand_id)
        .join(MrfRequest, MrfRequest.id == Job.mrf_request_id)
        .outerjoin(User, User.id == MrfRequest.recruiter_user_id)
        .outerjoin(hired, hired.c.mrf_id == MrfRequest.id)
        .where(*open_jobs)
        .order_by(Job.created_at.desc(), Job.id)
        .limit(limit)
    )).all()
    today = datetime.now(APP_TIMEZONE).date()
    positions = [
        HiringPosition(
            job_id=r.id, brand_id=r.brand_id, title=r.title, brand_name=r.brand_name,
            filled=r.filled, needed=r.headcount,
            days_open=(today - to_app_tz(r.created_at).date()).days if r.created_at else None,
            recruiter_name=r.full_name,
        )
        for r in rows
    ]

    # One unit per request: the brand's unit of its earliest-created linked job.
    first_job = (
        select(Job.mrf_request_id.label("mrf_id"), Brand.business_unit_id.label("unit_id"))
        .join(Brand, Brand.id == Job.brand_id)
        .where(Job.mrf_request_id.is_not(None))
        .distinct(Job.mrf_request_id)
        .order_by(Job.mrf_request_id, Job.created_at, Job.id)
        .subquery()
    )
    sums = (await db.execute(
        select(
            first_job.c.unit_id,
            func.count().label("requests"),
            func.sum(filled).label("filled"),
            func.sum(MrfRequest.headcount).label("needed"),
        )
        .select_from(MrfRequest)
        .outerjoin(first_job, first_job.c.mrf_id == MrfRequest.id)
        .outerjoin(hired, hired.c.mrf_id == MrfRequest.id)
        .where(MrfRequest.status.in_(MRF_HIRING_COUNTED_STATUSES), MrfRequest.headcount.is_not(None), *submitted)
        .group_by(first_job.c.unit_id)
    )).all()
    by_unit = {r.unit_id: r for r in sums}
    unit_rows = (await db.execute(
        select(BusinessUnit.id, BusinessUnit.name).where(BusinessUnit.archived_at.is_(None)).order_by(BusinessUnit.name)
    )).all()
    units = [
        HiringUnit(
            id=u.id, name=u.name,
            filled=by_unit[u.id].filled if u.id in by_unit else 0,
            needed=by_unit[u.id].needed if u.id in by_unit else 0,
        )
        for u in unit_rows
    ]
    known = {u.id for u in unit_rows}
    response.headers["Cache-Control"] = "no-store"
    return HiringPositionsResponse(
        positions=positions,
        positions_total=total,
        units=units,
        unassigned_mrfs=sum(r.requests for r in sums if r.unit_id not in known),
    )


@router.get("/days-to-hire", response_model=DaysToHireResponse)
async def get_days_to_hire(response: Response, db: AsyncSession = Depends(get_db)):
    # Hire time is applications.overridden_at of a HIRED application (docs/API_CONTRACT.md). One aggregate query.
    now = datetime.now(APP_TIMEZONE)
    starts = []
    for back in range(5, -2, -1):
        year, month = divmod(now.year * 12 + now.month - 1 - back, 12)
        starts.append(datetime(year, month + 1, 1, tzinfo=APP_TIMEZONE))
    days = func.extract("epoch", Application.overridden_at - Application.created_at) / 86400
    columns = []
    for start, end in zip(starts, starts[1:]):
        inside = and_(Application.overridden_at >= start, Application.overridden_at < end)
        columns += [func.count(days).filter(inside), func.sum(days).filter(inside)]
    row = (await db.execute(select(*columns).where(Application.status == "HIRED"))).one()

    def average(total, hires):
        return int(float(total) / hires + 0.5) if hires else None

    months = [
        DaysToHireMonth(month=start.strftime("%Y-%m"), hires=row[2 * i], average_days=average(row[2 * i + 1], row[2 * i]))
        for i, start in enumerate(starts[:-1])
    ]
    hires = sum(row[0::2])
    response.headers["Cache-Control"] = "no-store"
    return DaysToHireResponse(average_days=average(sum(v or 0 for v in row[1::2]), hires), hires=hires, months=months)


# docs/API_CONTRACT.md, Candidate stage checklist.
from app.models import CandidateChecklistItem, CandidateChecklistTick
from app.schemas import CandidateChecklistEntry, CandidateChecklistResponse


@router.get("/candidates/{candidate_id}/checklist", response_model=CandidateChecklistResponse)
async def list_candidate_checklist(
    candidate_id: uuid.UUID,
    stage: str = Query(...),
    page: int = Query(1, ge=1),
    limit: int = Query(50, ge=1, le=100),
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    if stage not in CANDIDATE_STAGE_VALUES:
        raise HTTPException(status_code=422, detail="stage must be one of: " + ", ".join(CANDIDATE_STAGE_VALUES))
    candidate = await db.get(Candidate, candidate_id)
    if candidate is None:
        raise HTTPException(status_code=404, detail="candidate not found")
    match = (CandidateChecklistItem.stage == stage) & CandidateChecklistItem.is_active.is_(True)
    total = (await db.execute(select(func.count()).select_from(CandidateChecklistItem).where(match))).scalar_one()
    rows = (await db.execute(
        select(CandidateChecklistItem, CandidateChecklistTick)
        .outerjoin(CandidateChecklistTick,
                   (CandidateChecklistTick.item_id == CandidateChecklistItem.id)
                   & (CandidateChecklistTick.application_id == candidate.application_id))
        .where(match)
        .order_by(CandidateChecklistItem.position, CandidateChecklistItem.id)
        .offset((page - 1) * limit)
        .limit(limit)
    )).all()
    names = await _user_names(db, [t.ticked_by_id for _, t in rows if t])
    data = [
        CandidateChecklistEntry(item_id=i.id, label=i.label, ticked=t is not None,
                                ticked_by_name=names.get(t.ticked_by_id) if t else None,
                                ticked_at=to_app_tz(t.ticked_at) if t else None)
        for i, t in rows
    ]
    return CandidateChecklistResponse(data=data, total=total)


async def _set_tick(db, candidate_id, item_id, user, tick):
    candidate = await db.get(Candidate, candidate_id, with_for_update=True)
    if candidate is None:
        raise HTTPException(status_code=404, detail="candidate not found")
    if candidate.locked_at is not None:
        raise HTTPException(status_code=409, detail="candidate is locked")
    item = await db.get(CandidateChecklistItem, item_id)
    if item is None or not item.is_active:
        raise HTTPException(status_code=404, detail="checklist item not found")
    existing = await db.get(CandidateChecklistTick, (candidate.application_id, item_id))
    if (existing is not None) != tick:
        if tick:
            db.add(CandidateChecklistTick(application_id=candidate.application_id, item_id=item_id,
                                          ticked_by_id=user.id))
        else:
            await db.delete(existing)
        db.add(CandidateEvent(application_id=candidate.application_id, actor_id=user.id,
                              event_type="checklist_ticked" if tick else "checklist_unticked",
                              note_body=item.label))
        await db.commit()
    return Response(status_code=204)


@router.put("/candidates/{candidate_id}/checklist/{item_id}", status_code=204)
async def tick_checklist_item(candidate_id: uuid.UUID, item_id: uuid.UUID, db: AsyncSession = Depends(get_db), current_user: User = Depends(get_current_user)):
    return await _set_tick(db, candidate_id, item_id, current_user, True)


@router.delete("/candidates/{candidate_id}/checklist/{item_id}", status_code=204)
async def untick_checklist_item(candidate_id: uuid.UUID, item_id: uuid.UUID, db: AsyncSession = Depends(get_db), current_user: User = Depends(get_current_user)):
    return await _set_tick(db, candidate_id, item_id, current_user, False)


# Candidate offer (docs/API_CONTRACT.md, "Candidate offer").
from app.models import CandidateOffer
from app.schemas import CandidateOfferItem, CandidateOfferUpdate

_OFFER_FIELDS = ("position_title", "basic_salary", "other_compensations", "work_arrangement", "start_date", "status", "remarks")


async def _offer_item(db, offer):
    names = await _user_names(db, [offer.updated_by_user_id])
    return CandidateOfferItem(
        **{f: getattr(offer, f) for f in _OFFER_FIELDS},
        updated_by_name=names.get(offer.updated_by_user_id),
        updated_at=to_app_tz(offer.updated_at),
    )


@router.get("/candidates/{candidate_id}/offer", response_model=CandidateOfferItem)
async def get_candidate_offer(candidate_id: uuid.UUID, response: Response, db: AsyncSession = Depends(get_db), current_user: User = Depends(get_current_user)):
    response.headers["Cache-Control"] = "no-store"
    candidate = await db.get(Candidate, candidate_id)
    if candidate is None:
        raise HTTPException(status_code=404, detail="candidate not found")
    offer = await db.get(CandidateOffer, candidate.application_id)
    if offer is not None:
        return await _offer_item(db, offer)
    title = (await db.execute(
        select(Job.title).join(Application, Application.job_id == Job.id).where(Application.id == candidate.application_id)
    )).scalar_one_or_none()
    return CandidateOfferItem(position_title=title[:150] if title else None, status="NOT_SENT")


@router.put("/candidates/{candidate_id}/offer", response_model=CandidateOfferItem)
async def save_candidate_offer(candidate_id: uuid.UUID, body: CandidateOfferUpdate, response: Response, db: AsyncSession = Depends(get_db), current_user: User = Depends(get_current_user)):
    response.headers["Cache-Control"] = "no-store"
    candidate = (await db.execute(select(Candidate).where(Candidate.id == candidate_id).with_for_update())).scalar_one_or_none()
    if candidate is None:
        raise HTTPException(status_code=404, detail="candidate not found")
    if candidate.locked_at is not None:
        raise HTTPException(status_code=409, detail="candidate is locked")
    offer = await db.get(CandidateOffer, candidate.application_id)
    if offer is None:
        title = (await db.execute(
            select(Job.title).join(Application, Application.job_id == Job.id).where(Application.id == candidate.application_id)
        )).scalar_one_or_none()
        before = dict.fromkeys(_OFFER_FIELDS)
        before.update(position_title=title[:150] if title else None, status="NOT_SENT")
        offer = CandidateOffer(application_id=candidate.application_id)
        db.add(offer)
    else:
        before = {f: getattr(offer, f) for f in _OFFER_FIELDS}
    changes = []
    for field in _OFFER_FIELDS:
        value = getattr(body, field)
        value = None if value == "" else value
        setattr(offer, field, value)
        was = None if before[field] == "" else before[field]
        if was != value:
            changes.append({"field": field, "old": _offer_json(was), "new": _offer_json(value)})
    if changes:
        db.add(CandidateOfferHistory(application_id=candidate.application_id, actor_user_id=current_user.id, changes=changes))
    offer.updated_by_user_id = current_user.id
    offer.updated_at = datetime.now(timezone.utc)
    item = await _offer_item(db, offer)
    await db.commit()
    return item


from app.models import CandidateOfferHistory
from app.schemas import CandidateOfferHistoryEntry, CandidateOfferHistoryResponse


def _offer_json(value):
    return value.isoformat() if isinstance(value, date) else value


@router.get("/candidates/{candidate_id}/offer/history", response_model=CandidateOfferHistoryResponse)
async def list_candidate_offer_history(candidate_id: uuid.UUID, response: Response, page: int = Query(1, ge=1), db: AsyncSession = Depends(get_db), current_user: User = Depends(get_current_user)):
    response.headers["Cache-Control"] = "no-store"
    candidate = await db.get(Candidate, candidate_id)
    if candidate is None:
        raise HTTPException(status_code=404, detail="candidate not found")
    where = CandidateOfferHistory.application_id == candidate.application_id
    total = (await db.execute(select(func.count()).select_from(CandidateOfferHistory).where(where))).scalar_one()
    rows = (await db.execute(
        select(CandidateOfferHistory).where(where)
        .order_by(CandidateOfferHistory.created_at.desc(), CandidateOfferHistory.id)
        .offset((page - 1) * 20).limit(20)
    )).scalars().all()
    names = await _user_names(db, [r.actor_user_id for r in rows])
    return CandidateOfferHistoryResponse(
        data=[CandidateOfferHistoryEntry(id=r.id, actor_name=names.get(r.actor_user_id), created_at=to_app_tz(r.created_at), changes=r.changes) for r in rows],
        total=total,
    )
