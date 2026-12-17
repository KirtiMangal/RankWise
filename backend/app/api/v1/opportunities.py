from datetime import datetime, timezone
from fastapi import APIRouter, Depends, Header, Response
from sqlalchemy import select
from sqlalchemy.orm import Session
from app.core.database import get_db
from app.core.deps import (
    get_assigned_opportunity_ids,
    get_current_institution,
    get_current_user,
    get_scoped_opportunity,
    require_roles,
)
from app.core.errors import ProblemException
from app.core.pagination import clamp_limit, decode_cursor, paginate_items
from app.core.security import utc_now
from app.domain.eligibility import evaluate_eligibility, validate_criteria
from app.domain.redaction import student_to_eval_dict
from app.models.models import (
    Institution,
    Opportunity,
    OpportunityCriteriaVersion,
    RecruiterAssignment,
    StudentProfile,
    User,
)
from app.schemas.schemas import (
    EligibilityPreviewRequest,
    OpportunityCreateRequest,
    OpportunityUpdateRequest,
    RecruiterAssignRequest,
)
from app.services.audit import record_audit_event
from app.services.notifications import create_notification

router = APIRouter(tags=["opportunities"])


def _get_latest_criteria(db: Session, opp: Opportunity) -> dict:
    crit = db.scalar(
        select(OpportunityCriteriaVersion).where(
            OpportunityCriteriaVersion.opportunity_id == opp.id,
            OpportunityCriteriaVersion.version == opp.current_criteria_version,
        )
    )
    return crit.criteria_json if crit else {}


def _serialize_opportunity(opp: Opportunity, criteria_json: dict) -> dict:
    return {
        "id": opp.id,
        "institutionId": opp.institution_id,
        "companyName": opp.company_name,
        "title": opp.title,
        "description": opp.description,
        "locations": opp.locations or [],
        "compensation": opp.compensation_json,
        "applicationDeadline": opp.application_deadline.isoformat().replace("+00:00", "Z"),
        "contactOwnerId": opp.contact_owner_id,
        "status": opp.status,
        "currentCriteriaVersion": opp.current_criteria_version,
        "etag": f'"{opp.etag_version}"',
        "criteria": criteria_json,
        "createdAt": opp.created_at.isoformat().replace("+00:00", "Z"),
        "updatedAt": opp.updated_at.isoformat().replace("+00:00", "Z"),
    }


def _parse_if_match(if_match: str | None) -> int | None:
    if not if_match:
        return None
    cleaned = if_match.strip().strip('"')
    if cleaned.startswith("W/"):
        cleaned = cleaned[2:].strip('"')
    try:
        return int(cleaned)
    except ValueError as exc:
        raise ProblemException(400, "Invalid If-Match ETag header.", code="invalid_request") from exc


@router.get("/opportunities")
def list_opportunities(
    limit: int | None = None,
    cursor: str | None = None,
    status: str | None = None,
    department: str | None = None,
    current_user: User = Depends(get_current_user),
    institution: Institution = Depends(get_current_institution),
    db: Session = Depends(get_db),
):
    page_limit = clamp_limit(limit)
    offset = decode_cursor(cursor)

    stmt = (
        select(Opportunity)
        .where(Opportunity.institution_id == current_user.institution_id)
        .order_by(Opportunity.application_deadline, Opportunity.id)
    )

    if current_user.role == "student":
        stmt = stmt.where(Opportunity.status == "published")
    elif current_user.role == "recruiter":
        assigned_ids = get_assigned_opportunity_ids(current_user, db)
        if not assigned_ids:
            return {"items": [], "nextCursor": None}
        stmt = stmt.where(Opportunity.id.in_(assigned_ids))

    if status and current_user.role != "student":
        stmt = stmt.where(Opportunity.status == status)

    opps = db.scalars(stmt).all()

    student_profile = None
    if current_user.role == "student":
        student_profile = db.scalar(select(StudentProfile).where(StudentProfile.user_id == current_user.id))

    enriched = []
    for opp in opps:
        crit = _get_latest_criteria(db, opp)
        if department:
            allowed = [b.lower() for b in (crit.get("allowedBranches") or [])]
            if allowed and department.strip().lower() not in allowed:
                continue
        item = _serialize_opportunity(opp, crit)
        if student_profile:
            item["myEligibility"] = evaluate_eligibility(
                student_data=student_to_eval_dict(student_profile),
                criteria=crit,
                criteria_version=opp.current_criteria_version,
                institution_scale=institution.cgpa_scale,
            )
        enriched.append(item)

    page, next_cursor = paginate_items(enriched, page_limit, offset)
    return {"items": page, "nextCursor": next_cursor}


@router.post("/opportunities", status_code=201)
def create_opportunity(
    payload: OpportunityCreateRequest,
    response: Response,
    current_user: User = Depends(require_roles("placement_officer", "university_admin", "recruiter")),
    institution: Institution = Depends(get_current_institution),
    db: Session = Depends(get_db),
):
    if current_user.role == "recruiter" and not (institution.policy_config or {}).get(
        "recruiter_can_create_opportunity", True
    ):
        raise ProblemException(403, "Institution policy does not allow recruiters to create opportunities.", code="forbidden")

    criteria_dict = payload.criteria.model_dump(exclude_none=True)
    validate_criteria(criteria_dict, institution.cgpa_scale)

    deadline = payload.applicationDeadline
    if deadline.tzinfo is None:
        deadline = deadline.replace(tzinfo=timezone.utc)

    opp = Opportunity(
        institution_id=institution.id,
        company_name=payload.companyName.strip(),
        title=payload.title.strip(),
        description=payload.description.strip(),
        locations=[loc.strip() for loc in payload.locations if loc.strip()],
        compensation_json=payload.compensation,
        application_deadline=deadline,
        contact_owner_id=current_user.id,
        status="draft",
        current_criteria_version=1,
        etag_version=1,
    )
    db.add(opp)
    db.flush()

    crit_row = OpportunityCriteriaVersion(
        opportunity_id=opp.id,
        version=1,
        criteria_json=criteria_dict,
        created_by=current_user.id,
    )
    db.add(crit_row)

    # Assign creator if recruiter, plus any explicitly specified recruiters
    recruiter_ids = set(payload.assignedRecruiterIds)
    if current_user.role == "recruiter":
        recruiter_ids.add(current_user.id)

    for rec_id in recruiter_ids:
        rec_user = db.get(User, rec_id)
        if not rec_user or rec_user.institution_id != institution.id or rec_user.role != "recruiter":
            raise ProblemException(422, f"Invalid recruiter assignment '{rec_id}'.", code="validation_failed")
        db.add(
            RecruiterAssignment(
                institution_id=institution.id,
                recruiter_user_id=rec_id,
                opportunity_id=opp.id,
            )
        )

    record_audit_event(
        db,
        institution_id=institution.id,
        actor_user_id=current_user.id,
        action="opportunity.created",
        resource_type="opportunity",
        resource_id=opp.id,
        after={"title": opp.title, "companyName": opp.company_name, "status": opp.status},
    )
    db.commit()
    db.refresh(opp)

    response.headers["ETag"] = f'"{opp.etag_version}"'
    return _serialize_opportunity(opp, criteria_dict)


@router.get("/opportunities/{opportunity_id}")
def get_opportunity(
    opportunity_id: str,
    response: Response,
    current_user: User = Depends(get_current_user),
    institution: Institution = Depends(get_current_institution),
    db: Session = Depends(get_db),
):
    opp = get_scoped_opportunity(opportunity_id, current_user, db)
    crit = _get_latest_criteria(db, opp)
    data = _serialize_opportunity(opp, crit)

    if current_user.role == "student":
        student = db.scalar(select(StudentProfile).where(StudentProfile.user_id == current_user.id))
        if student:
            data["myEligibility"] = evaluate_eligibility(
                student_data=student_to_eval_dict(student),
                criteria=crit,
                criteria_version=opp.current_criteria_version,
                institution_scale=institution.cgpa_scale,
            )

    response.headers["ETag"] = f'"{opp.etag_version}"'
    return data


@router.patch("/opportunities/{opportunity_id}")
def update_opportunity(
    opportunity_id: str,
    payload: OpportunityUpdateRequest,
    response: Response,
    if_match: str | None = Header(default=None, alias="If-Match"),
    current_user: User = Depends(require_roles("placement_officer", "university_admin", "recruiter")),
    institution: Institution = Depends(get_current_institution),
    db: Session = Depends(get_db),
):
    opp = get_scoped_opportunity(opportunity_id, current_user, db, require_write_access=True)

    expected_etag = _parse_if_match(if_match)
    if expected_etag is None or expected_etag != opp.etag_version:
        raise ProblemException(
            409,
            f"If-Match ETag mismatch. Current version is \"{opp.etag_version}\".",
            code="conflict",
        )

    before = {"title": opp.title, "status": opp.status, "criteriaVersion": opp.current_criteria_version}

    if payload.companyName is not None:
        opp.company_name = payload.companyName.strip()
    if payload.title is not None:
        opp.title = payload.title.strip()
    if payload.description is not None:
        opp.description = payload.description.strip()
    if payload.locations is not None:
        opp.locations = [loc.strip() for loc in payload.locations if loc.strip()]
    if payload.compensation is not None:
        opp.compensation_json = payload.compensation
    if payload.applicationDeadline is not None:
        dl = payload.applicationDeadline
        opp.application_deadline = dl.replace(tzinfo=timezone.utc) if dl.tzinfo is None else dl
    if payload.status is not None:
        opp.status = payload.status

    current_crit = _get_latest_criteria(db, opp)
    if payload.criteria is not None:
        new_crit = payload.criteria.model_dump(exclude_none=True)
        validate_criteria(new_crit, institution.cgpa_scale)
        opp.current_criteria_version += 1
        db.add(
            OpportunityCriteriaVersion(
                opportunity_id=opp.id,
                version=opp.current_criteria_version,
                criteria_json=new_crit,
                created_by=current_user.id,
            )
        )
        current_crit = new_crit

    opp.etag_version += 1
    record_audit_event(
        db,
        institution_id=institution.id,
        actor_user_id=current_user.id,
        action="opportunity.updated",
        resource_type="opportunity",
        resource_id=opp.id,
        before=before,
        after={"title": opp.title, "status": opp.status, "criteriaVersion": opp.current_criteria_version},
    )
    db.commit()
    db.refresh(opp)

    response.headers["ETag"] = f'"{opp.etag_version}"'
    return _serialize_opportunity(opp, current_crit)


@router.post("/opportunities/{opportunity_id}/eligibility-preview")
def preview_eligibility(
    opportunity_id: str,
    payload: EligibilityPreviewRequest,
    current_user: User = Depends(require_roles("placement_officer", "university_admin", "recruiter")),
    institution: Institution = Depends(get_current_institution),
    db: Session = Depends(get_db),
):
    opp = get_scoped_opportunity(opportunity_id, current_user, db)
    criteria_dict = payload.criteria.model_dump(exclude_none=True)
    validate_criteria(criteria_dict, institution.cgpa_scale)

    students = db.scalars(
        select(StudentProfile)
        .where(StudentProfile.institution_id == institution.id)
        .order_by(StudentProfile.roll_number)
    ).all()

    counts = {"eligible": 0, "ineligible": 0, "needs_review": 0}
    samples = []
    for stu in students:
        res = evaluate_eligibility(
            student_data=student_to_eval_dict(stu),
            criteria=criteria_dict,
            criteria_version=opp.current_criteria_version,
            institution_scale=institution.cgpa_scale,
        )
        counts[res["status"]] += 1
        if len(samples) < 25:
            samples.append({
                "studentId": stu.id,
                "displayName": stu.display_name,
                "department": stu.department,
                "graduationYear": stu.graduation_year,
                "eligibility": res,
            })

    return {
        "opportunityId": opp.id,
        "totalEvaluated": len(students),
        "counts": counts,
        "samples": samples,
    }


@router.post("/opportunities/{opportunity_id}/publish")
def publish_opportunity(
    opportunity_id: str,
    response: Response,
    current_user: User = Depends(require_roles("placement_officer", "university_admin", "recruiter")),
    institution: Institution = Depends(get_current_institution),
    db: Session = Depends(get_db),
):
    opp = get_scoped_opportunity(opportunity_id, current_user, db, require_write_access=True)
    crit = _get_latest_criteria(db, opp)
    validate_criteria(crit, institution.cgpa_scale)

    if opp.status == "closed":
        raise ProblemException(409, "Closed opportunities cannot be republished directly.", code="conflict")

    before_status = opp.status
    opp.status = "published"
    opp.etag_version += 1

    record_audit_event(
        db,
        institution_id=institution.id,
        actor_user_id=current_user.id,
        action="opportunity.published",
        resource_type="opportunity",
        resource_id=opp.id,
        before={"status": before_status},
        after={"status": opp.status},
    )

    # Notify eligible students in-app
    students = db.scalars(select(StudentProfile).where(StudentProfile.institution_id == institution.id)).all()
    for stu in students:
        res = evaluate_eligibility(
            student_data=student_to_eval_dict(stu),
            criteria=crit,
            criteria_version=opp.current_criteria_version,
            institution_scale=institution.cgpa_scale,
        )
        if res["status"] in {"eligible", "needs_review"}:
            create_notification(
                db,
                institution_id=institution.id,
                recipient_user_id=stu.user_id,
                event_type="opportunity_published",
                title=f"New opportunity: {opp.company_name} — {opp.title}",
                body=f"{opp.company_name} published '{opp.title}'. Current check: {res['status']}.",
                resource_type="opportunity",
                resource_id=opp.id,
                dedupe_key=f"opp_pub:{opp.id}",
            )

    db.commit()
    db.refresh(opp)
    response.headers["ETag"] = f'"{opp.etag_version}"'
    return _serialize_opportunity(opp, crit)


@router.post("/opportunities/{opportunity_id}/close")
def close_opportunity(
    opportunity_id: str,
    response: Response,
    current_user: User = Depends(require_roles("placement_officer", "university_admin", "recruiter")),
    db: Session = Depends(get_db),
):
    opp = get_scoped_opportunity(opportunity_id, current_user, db, require_write_access=True)
    before_status = opp.status
    opp.status = "closed"
    opp.etag_version += 1

    record_audit_event(
        db,
        institution_id=opp.institution_id,
        actor_user_id=current_user.id,
        action="opportunity.closed",
        resource_type="opportunity",
        resource_id=opp.id,
        before={"status": before_status},
        after={"status": "closed"},
    )
    db.commit()
    db.refresh(opp)
    response.headers["ETag"] = f'"{opp.etag_version}"'
    return _serialize_opportunity(opp, _get_latest_criteria(db, opp))


@router.get("/opportunities/{opportunity_id}/eligibility")
def get_opportunity_eligibility(
    opportunity_id: str,
    studentId: str | None = None,
    current_user: User = Depends(get_current_user),
    institution: Institution = Depends(get_current_institution),
    db: Session = Depends(get_db),
):
    opp = get_scoped_opportunity(opportunity_id, current_user, db)
    crit = _get_latest_criteria(db, opp)

    if current_user.role == "student":
        student = db.scalar(select(StudentProfile).where(StudentProfile.user_id == current_user.id))
        if not student:
            raise ProblemException(404, "Student profile not found.", code="not_found")
        if studentId and studentId != student.id:
            raise ProblemException(403, "Students can only view their own eligibility.", code="forbidden")
        return evaluate_eligibility(
            student_data=student_to_eval_dict(student),
            criteria=crit,
            criteria_version=opp.current_criteria_version,
            institution_scale=institution.cgpa_scale,
        )

    if studentId:
        student = db.get(StudentProfile, studentId)
        if not student or student.institution_id != institution.id:
            raise ProblemException(404, "Student not found.", code="not_found")
        return evaluate_eligibility(
            student_data=student_to_eval_dict(student),
            criteria=crit,
            criteria_version=opp.current_criteria_version,
            institution_scale=institution.cgpa_scale,
        )

    # Cohort summary for staff / assigned recruiter
    students = db.scalars(select(StudentProfile).where(StudentProfile.institution_id == institution.id)).all()
    summary = {"eligible": 0, "ineligible": 0, "needs_review": 0}
    for stu in students:
        res = evaluate_eligibility(
            student_data=student_to_eval_dict(stu),
            criteria=crit,
            criteria_version=opp.current_criteria_version,
            institution_scale=institution.cgpa_scale,
        )
        summary[res["status"]] += 1

    return {
        "opportunityId": opp.id,
        "criteriaVersion": opp.current_criteria_version,
        "counts": summary,
    }


@router.post("/opportunities/{opportunity_id}/recruiters", status_code=201)
def assign_recruiter(
    opportunity_id: str,
    payload: RecruiterAssignRequest,
    current_user: User = Depends(require_roles("placement_officer", "university_admin")),
    db: Session = Depends(get_db),
):
    opp = get_scoped_opportunity(opportunity_id, current_user, db, require_write_access=True)
    rec = db.get(User, payload.recruiterUserId)
    if not rec or rec.institution_id != current_user.institution_id or rec.role != "recruiter":
        raise ProblemException(422, "Target user must be an active recruiter in this institution.", code="validation_failed")

    existing = db.scalar(
        select(RecruiterAssignment).where(
            RecruiterAssignment.recruiter_user_id == rec.id,
            RecruiterAssignment.opportunity_id == opp.id,
        )
    )
    if existing:
        raise ProblemException(409, "Recruiter is already assigned to this opportunity.", code="conflict")

    asg = RecruiterAssignment(
        institution_id=current_user.institution_id,
        recruiter_user_id=rec.id,
        opportunity_id=opp.id,
    )
    db.add(asg)
    record_audit_event(
        db,
        institution_id=current_user.institution_id,
        actor_user_id=current_user.id,
        action="opportunity.recruiter_assigned",
        resource_type="opportunity",
        resource_id=opp.id,
        after={"recruiterUserId": rec.id},
    )
    db.commit()
    return {"id": asg.id, "opportunityId": opp.id, "recruiterUserId": rec.id}
