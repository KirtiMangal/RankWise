from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.orm import Session
from app.core.database import get_db
from app.core.deps import get_current_institution, require_roles
from app.core.pagination import clamp_limit, decode_cursor, paginate_items
from app.models.models import AuditEvent, Institution, User
from app.schemas.schemas import InstitutionPolicyUpdateRequest
from app.services.audit import record_audit_event

router = APIRouter(tags=["institution-admin"])


@router.get("/institution/policy")
def get_institution_policy(
    _: User = Depends(require_roles("university_admin", "placement_officer")),
    institution: Institution = Depends(get_current_institution),
):
    return {
        "institutionId": institution.id,
        "name": institution.name,
        "cgpaScale": institution.cgpa_scale,
        "allowedStages": institution.allowed_stages,
        "policyConfig": institution.policy_config,
    }


@router.patch("/institution/policy")
def update_institution_policy(
    payload: InstitutionPolicyUpdateRequest,
    current_user: User = Depends(require_roles("university_admin")),
    institution: Institution = Depends(get_current_institution),
    db: Session = Depends(get_db),
):
    before = {"allowedStages": list(institution.allowed_stages), "policyConfig": dict(institution.policy_config)}
    policy = dict(institution.policy_config or {})

    updates = payload.model_dump(exclude_none=True)
    if "allowed_stages" in updates:
        institution.allowed_stages = updates.pop("allowed_stages")
    for k, v in updates.items():
        policy[k] = v
    institution.policy_config = policy

    record_audit_event(
        db,
        institution_id=institution.id,
        actor_user_id=current_user.id,
        action="institution.policy_updated",
        resource_type="institution",
        resource_id=institution.id,
        before=before,
        after={"allowedStages": institution.allowed_stages, "policyConfig": institution.policy_config},
    )
    db.commit()
    db.refresh(institution)
    return {
        "institutionId": institution.id,
        "name": institution.name,
        "cgpaScale": institution.cgpa_scale,
        "allowedStages": institution.allowed_stages,
        "policyConfig": institution.policy_config,
    }


@router.get("/audit-events")
def list_audit_events(
    limit: int | None = None,
    cursor: str | None = None,
    action: str | None = None,
    current_user: User = Depends(require_roles("university_admin", "placement_officer")),
    db: Session = Depends(get_db),
):
    page_limit = clamp_limit(limit)
    offset = decode_cursor(cursor)

    stmt = (
        select(AuditEvent)
        .where(AuditEvent.institution_id == current_user.institution_id)
        .order_by(AuditEvent.created_at.desc(), AuditEvent.id)
    )
    if action:
        stmt = stmt.where(AuditEvent.action == action)
    events = db.scalars(stmt).all()
    page, next_cursor = paginate_items(events, page_limit, offset)

    return {
        "items": [
            {
                "id": e.id,
                "actorUserId": e.actor_user_id,
                "action": e.action,
                "resourceType": e.resource_type,
                "resourceId": e.resource_id,
                "before": e.before_json,
                "after": e.after_json,
                "requestId": e.request_id,
                "createdAt": e.created_at.isoformat().replace("+00:00", "Z"),
            }
            for e in page
        ],
        "nextCursor": next_cursor,
    }
