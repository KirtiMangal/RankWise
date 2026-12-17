from datetime import timezone
from fastapi import APIRouter, Depends, Header
from fastapi.responses import JSONResponse
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, selectinload
from app.core.database import get_db
from app.core.deps import (
    get_assigned_opportunity_ids,
    get_current_institution,
    get_current_user,
    get_scoped_opportunity,
    require_roles,
)
from app.core.errors import ProblemException
from app.core.idempotency import check_idempotency, save_idempotency
from app.core.pagination import clamp_limit, decode_cursor, paginate_items
from app.core.security import utc_now
from app.domain.eligibility import evaluate_eligibility
from app.domain.redaction import serialize_application_for_role, serialize_student_for_role, student_to_eval_dict
from app.domain.stages import validate_stage_transition
from app.models.models import (
    Application,
    ApplicationNote,
    ApplicationTransition,
    Institution,
    Opportunity,
    OpportunityCriteriaVersion,
    ResumeFile,
    StudentProfile,
    User,
)
from app.schemas.schemas import (
    ApplicationNoteRequest,
    ApplicationSubmitRequest,
    ApplicationTransitionRequest,
    ApplicationWithdrawRequest,
)
from app.services.audit import record_audit_event
from app.services.notifications import create_notification

router = APIRouter(tags=["applications"])


def _get_scoped_application(application_id: str, user: User, db: Session) -> Application:
    stmt = (
        select(Application)
        .options(selectinload(Application.transitions), selectinload(Application.notes))
        .where(Application.id == application_id)
    )
    app_obj = db.scalar(stmt)
    if not app_obj or app_obj.institution_id != user.institution_id:
        raise ProblemException(404, "Application not found.", code="not_found")

    if user.role == "student":
        student = db.scalar(select(StudentProfile).where(StudentProfile.user_id == user.id))
        if not student or app_obj.student_id != student.id:
            raise ProblemException(403, "You may only access your own applications.", code="forbidden")
    elif user.role == "recruiter":
        assigned_ids = get_assigned_opportunity_ids(user, db)
        if app_obj.opportunity_id not in assigned_ids:
            raise ProblemException(403, "Application belongs to an unassigned opportunity.", code="forbidden")

    return app_obj


@router.post("/opportunities/{opportunity_id}/applications", status_code=201)
def submit_application(
    opportunity_id: str,
    payload: ApplicationSubmitRequest,
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
    current_user: User = Depends(require_roles("student")),
    institution: Institution = Depends(get_current_institution),
    db: Session = Depends(get_db),
):
    endpoint_key = f"POST:/opportunities/{opportunity_id}/applications"
    raw_payload = payload.model_dump()
    cached = check_idempotency(
        db=db,
        institution_id=institution.id,
        user_id=current_user.id,
        endpoint=endpoint_key,
        idempotency_key=idempotency_key,
        payload=raw_payload,
    )
    if cached is not None:
        return cached

    opp = db.get(Opportunity, opportunity_id)
    if not opp or opp.institution_id != institution.id:
        raise ProblemException(404, "Opportunity not found.", code="not_found")
    if opp.status == "draft":
        raise ProblemException(404, "Opportunity not found.", code="not_found")

    now = utc_now()
    deadline = opp.application_deadline
    if deadline.tzinfo is None:
        deadline = deadline.replace(tzinfo=timezone.utc)

    if opp.status != "published" or now > deadline:
        raise ProblemException(410, "This opportunity is closed or past its application deadline.", code="opportunity_closed")

    student = db.scalar(select(StudentProfile).where(StudentProfile.user_id == current_user.id))
    if not student:
        raise ProblemException(422, "Student profile must exist before applying.", code="validation_failed")

    expected_ack = (institution.policy_config or {}).get("acknowledgement_version", "placement-terms-2026-01")
    if payload.acknowledgementVersion != expected_ack:
        raise ProblemException(
            422,
            f"Acknowledgement version '{expected_ack}' is required.",
            code="validation_failed",
        )

    # Duplicate active application check
    existing_active = db.scalar(
        select(Application).where(
            Application.opportunity_id == opp.id,
            Application.student_id == student.id,
            Application.status != "withdrawn",
        )
    )
    if existing_active:
        raise ProblemException(409, "You already have an active application for this opportunity.", code="conflict")

    # Server-side eligibility re-evaluation against current criteria
    crit_row = db.scalar(
        select(OpportunityCriteriaVersion).where(
            OpportunityCriteriaVersion.opportunity_id == opp.id,
            OpportunityCriteriaVersion.version == opp.current_criteria_version,
        )
    )
    criteria = crit_row.criteria_json if crit_row else {}
    eligibility = evaluate_eligibility(
        student_data=student_to_eval_dict(student),
        criteria=criteria,
        criteria_version=opp.current_criteria_version,
        institution_scale=institution.cgpa_scale,
        evaluated_at=now,
    )

    allow_needs_review = bool((institution.policy_config or {}).get("allow_needs_review_apply", False))
    if eligibility["status"] == "ineligible":
        raise ProblemException(
            422,
            "You do not meet the eligibility criteria for this opportunity.",
            code="validation_failed",
        )
    if eligibility["status"] == "needs_review" and not allow_needs_review:
        raise ProblemException(
            422,
            "Eligibility requires academic record review before applying.",
            code="validation_failed",
        )

    resume_id = payload.resumeId or student.active_resume_id
    if resume_id:
        res_obj = db.get(ResumeFile, resume_id)
        if not res_obj or res_obj.student_id != student.id:
            raise ProblemException(422, "Referenced resume does not belong to student.", code="validation_failed")

    profile_snapshot = serialize_student_for_role(student, role="placement_officer", institution=institution)

    app_obj = Application(
        institution_id=institution.id,
        opportunity_id=opp.id,
        student_id=student.id,
        status="applied",
        criteria_version=opp.current_criteria_version,
        eligibility_snapshot_json=eligibility,
        profile_snapshot_json=profile_snapshot,
        resume_id_snapshot=resume_id,
        acknowledgement_version=payload.acknowledgementVersion,
        version=1,
    )
    db.add(app_obj)
    try:
        db.flush()
    except IntegrityError as exc:
        db.rollback()
        raise ProblemException(409, "Duplicate active application is not allowed.", code="conflict") from exc

    db.add(
        ApplicationTransition(
            application_id=app_obj.id,
            from_status=None,
            to_status="applied",
            actor_user_id=current_user.id,
            reason="Student submitted application",
        )
    )
    record_audit_event(
        db,
        institution_id=institution.id,
        actor_user_id=current_user.id,
        action="application.submitted",
        resource_type="application",
        resource_id=app_obj.id,
        after={"opportunityId": opp.id, "criteriaVersion": opp.current_criteria_version, "status": "applied"},
    )
    create_notification(
        db,
        institution_id=institution.id,
        recipient_user_id=current_user.id,
        event_type="application_submitted",
        title=f"Application submitted: {opp.company_name}",
        body=f"Your application for {opp.title} at {opp.company_name} was received.",
        resource_type="application",
        resource_id=app_obj.id,
        dedupe_key=f"app_sub:{app_obj.id}",
    )

    db.refresh(app_obj)
    response_body = serialize_application_for_role(
        app_obj,
        role=current_user.role,
        opportunity_title=opp.title,
        company_name=opp.company_name,
        student_display_name=student.display_name,
        include_details=False,
    )
    save_idempotency(
        db=db,
        institution_id=institution.id,
        user_id=current_user.id,
        endpoint=endpoint_key,
        idempotency_key=idempotency_key,
        payload=raw_payload,
        response_status=201,
        response_body=response_body,
    )
    db.commit()
    return JSONResponse(status_code=201, content=response_body)


@router.get("/applications")
def list_applications(
    limit: int | None = None,
    cursor: str | None = None,
    opportunityId: str | None = None,
    status: str | None = None,
    department: str | None = None,
    sortBy: str = "submittedAt",
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    page_limit = clamp_limit(limit)
    offset = decode_cursor(cursor)

    stmt = select(Application).where(Application.institution_id == current_user.institution_id)

    if current_user.role == "student":
        student = db.scalar(select(StudentProfile).where(StudentProfile.user_id == current_user.id))
        if not student:
            return {"items": [], "nextCursor": None}
        stmt = stmt.where(Application.student_id == student.id)
    elif current_user.role == "recruiter":
        assigned_ids = get_assigned_opportunity_ids(current_user, db)
        if opportunityId and opportunityId not in assigned_ids:
            raise ProblemException(403, "Recruiter is not assigned to this opportunity.", code="forbidden")
        if not assigned_ids:
            return {"items": [], "nextCursor": None}
        stmt = stmt.where(Application.opportunity_id.in_(assigned_ids))

    if opportunityId:
        stmt = stmt.where(Application.opportunity_id == opportunityId)
    if status:
        stmt = stmt.where(Application.status == status)

    apps = db.scalars(stmt).all()

    if department:
        dept_low = department.strip().lower()
        apps = [
            a
            for a in apps
            if ((a.profile_snapshot_json or {}).get("department") or "").lower() == dept_low
        ]

    # Transparent sorting with disclosed ranking inputs (FR-17)
    opp_cache: dict[str, Opportunity] = {}
    crit_cache: dict[tuple[str, int], dict] = {}
    for a in apps:
        if a.opportunity_id not in opp_cache:
            opp_obj = db.get(Opportunity, a.opportunity_id)
            if opp_obj:
                opp_cache[a.opportunity_id] = opp_obj
        key = (a.opportunity_id, a.criteria_version)
        if key not in crit_cache:
            crit_row = db.scalar(
                select(OpportunityCriteriaVersion).where(
                    OpportunityCriteriaVersion.opportunity_id == a.opportunity_id,
                    OpportunityCriteriaVersion.version == a.criteria_version,
                )
            )
            crit_cache[key] = crit_row.criteria_json if crit_row else {}

    def _skill_overlap(app_item: Application) -> int:
        crit = crit_cache.get((app_item.opportunity_id, app_item.criteria_version), {})
        req = {str(s).strip().lower() for s in (crit.get("requiredSkills") or [])}
        stu_sk = {str(s).strip().lower() for s in ((app_item.profile_snapshot_json or {}).get("skills") or [])}
        return len(req & stu_sk)

    if sortBy == "cgpa":
        apps.sort(key=lambda a: float((a.profile_snapshot_json or {}).get("cgpa") or 0.0), reverse=True)
    elif sortBy == "skillMatchCount":
        apps.sort(key=_skill_overlap, reverse=True)
    else:
        apps.sort(key=lambda a: (a.submitted_at, a.id), reverse=True)

    page, next_cursor = paginate_items(apps, page_limit, offset)
    items = []
    for a in page:
        opp = opp_cache.get(a.opportunity_id)
        item = serialize_application_for_role(
            a,
            role=current_user.role,
            opportunity_title=opp.title if opp else None,
            company_name=opp.company_name if opp else None,
            include_details=False,
        )
        if current_user.role in {"placement_officer", "recruiter", "university_admin"}:
            snap = a.profile_snapshot_json or {}
            item["rankingSignals"] = {
                "cgpa": snap.get("cgpa"),
                "skillMatchCount": _skill_overlap(a),
                "projectsCount": len(snap.get("projects") or []),
                "disclosedInputs": ["cgpa", "skillMatchCount", "projectsCount"],
                "advisoryOnly": True,
            }
        items.append(item)

    return {"items": items, "nextCursor": next_cursor}


@router.get("/applications/{application_id}")
def get_application(
    application_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    app_obj = _get_scoped_application(application_id, current_user, db)
    opp = db.get(Opportunity, app_obj.opportunity_id)
    return serialize_application_for_role(
        app_obj,
        role=current_user.role,
        opportunity_title=opp.title if opp else None,
        company_name=opp.company_name if opp else None,
        include_details=True,
    )


@router.post("/applications/{application_id}/withdraw")
def withdraw_application(
    application_id: str,
    payload: ApplicationWithdrawRequest | None = None,
    current_user: User = Depends(require_roles("student")),
    institution: Institution = Depends(get_current_institution),
    db: Session = Depends(get_db),
):
    app_obj = _get_scoped_application(application_id, current_user, db)
    allowed_withdraw = set(
        (institution.policy_config or {}).get(
            "withdrawal_allowed_statuses",
            ["applied", "screening", "assessment", "interview"],
        )
    )
    if app_obj.status not in allowed_withdraw:
        raise ProblemException(
            409,
            f"Application in '{app_obj.status}' status cannot be withdrawn under institution policy.",
            code="conflict",
        )

    before_status = app_obj.status
    app_obj.status = "withdrawn"
    app_obj.version += 1
    reason = payload.reason if payload and payload.reason else "Withdrawn by student"
    db.add(
        ApplicationTransition(
            application_id=app_obj.id,
            from_status=before_status,
            to_status="withdrawn",
            actor_user_id=current_user.id,
            reason=reason,
        )
    )
    record_audit_event(
        db,
        institution_id=institution.id,
        actor_user_id=current_user.id,
        action="application.withdrawn",
        resource_type="application",
        resource_id=app_obj.id,
        before={"status": before_status},
        after={"status": "withdrawn"},
    )
    db.commit()
    app_obj = _get_scoped_application(application_id, current_user, db)
    opp = db.get(Opportunity, app_obj.opportunity_id)
    return serialize_application_for_role(
        app_obj,
        role=current_user.role,
        opportunity_title=opp.title if opp else None,
        company_name=opp.company_name if opp else None,
        include_details=True,
    )


@router.post("/applications/{application_id}/transitions")
def transition_application(
    application_id: str,
    payload: ApplicationTransitionRequest,
    current_user: User = Depends(require_roles("placement_officer", "recruiter", "university_admin")),
    institution: Institution = Depends(get_current_institution),
    db: Session = Depends(get_db),
):
    app_obj = _get_scoped_application(application_id, current_user, db)
    if payload.expectedVersion != app_obj.version:
        raise ProblemException(
            409,
            f"Stale application version. Current version is {app_obj.version}.",
            code="conflict",
        )

    validate_stage_transition(
        current_status=app_obj.status,
        to_status=payload.toStatus,
        allowed_stages=institution.allowed_stages,
    )

    before_status = app_obj.status
    app_obj.status = payload.toStatus
    app_obj.version += 1

    db.add(
        ApplicationTransition(
            application_id=app_obj.id,
            from_status=before_status,
            to_status=payload.toStatus,
            actor_user_id=current_user.id,
            reason=payload.reason,
        )
    )
    record_audit_event(
        db,
        institution_id=institution.id,
        actor_user_id=current_user.id,
        action="application.transitioned",
        resource_type="application",
        resource_id=app_obj.id,
        before={"status": before_status, "version": payload.expectedVersion},
        after={"status": payload.toStatus, "version": app_obj.version, "reason": payload.reason},
    )

    student = db.get(StudentProfile, app_obj.student_id)
    opp = db.get(Opportunity, app_obj.opportunity_id)
    if student and opp:
        create_notification(
            db,
            institution_id=institution.id,
            recipient_user_id=student.user_id,
            event_type="application_status_changed",
            title=f"Application update: {opp.company_name}",
            body=f"Your application for {opp.title} moved from {before_status} to {payload.toStatus}.",
            resource_type="application",
            resource_id=app_obj.id,
            dedupe_key=f"app_trn:{app_obj.id}:{app_obj.version}",
        )

    db.commit()
    app_obj = _get_scoped_application(application_id, current_user, db)
    return serialize_application_for_role(
        app_obj,
        role=current_user.role,
        opportunity_title=opp.title if opp else None,
        company_name=opp.company_name if opp else None,
        include_details=True,
    )


@router.post("/applications/{application_id}/notes", status_code=201)
def add_application_note(
    application_id: str,
    payload: ApplicationNoteRequest,
    current_user: User = Depends(require_roles("placement_officer", "recruiter", "university_admin")),
    db: Session = Depends(get_db),
):
    app_obj = _get_scoped_application(application_id, current_user, db)
    note = ApplicationNote(
        application_id=app_obj.id,
        author_user_id=current_user.id,
        visibility=payload.visibility,
        body=payload.body.strip(),
    )
    db.add(note)
    db.commit()
    db.refresh(note)
    return {
        "id": note.id,
        "applicationId": app_obj.id,
        "authorUserId": note.author_user_id,
        "visibility": note.visibility,
        "body": note.body,
        "createdAt": note.created_at.isoformat().replace("+00:00", "Z"),
    }
