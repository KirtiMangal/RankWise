from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.orm import Session
from app.core.database import get_db
from app.core.deps import get_current_institution, get_current_user, get_scoped_opportunity, require_roles
from app.core.errors import ProblemException
from app.core.pagination import clamp_limit, decode_cursor, paginate_items
from app.core.security import new_id, utc_now
from app.domain.eligibility import evaluate_eligibility
from app.domain.redaction import student_to_eval_dict
from app.models.models import (
    Application,
    Institution,
    Notification,
    OpportunityCriteriaVersion,
    StudentProfile,
    User,
)
from app.schemas.schemas import AnnouncementRequest
from app.services.audit import record_audit_event
from app.services.notifications import create_notification

router = APIRouter(tags=["notifications"])


def _serialize_notification(n: Notification) -> dict:
    return {
        "id": n.id,
        "eventType": n.event_type,
        "title": n.title,
        "body": n.body,
        "resourceType": n.resource_type,
        "resourceId": n.resource_id,
        "readAt": n.read_at.isoformat().replace("+00:00", "Z") if n.read_at else None,
        "createdAt": n.created_at.isoformat().replace("+00:00", "Z"),
    }


@router.get("/notifications")
def list_notifications(
    limit: int | None = None,
    cursor: str | None = None,
    unreadOnly: bool = False,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    page_limit = clamp_limit(limit)
    offset = decode_cursor(cursor)

    stmt = (
        select(Notification)
        .where(Notification.recipient_user_id == current_user.id)
        .order_by(Notification.created_at.desc(), Notification.id)
    )
    if unreadOnly:
        stmt = stmt.where(Notification.read_at.is_(None))

    notifs = db.scalars(stmt).all()
    page, next_cursor = paginate_items(notifs, page_limit, offset)
    return {
        "items": [_serialize_notification(n) for n in page],
        "unreadCount": sum(1 for n in notifs if n.read_at is None),
        "nextCursor": next_cursor,
    }


@router.post("/notifications/{notification_id}/read")
def mark_notification_read(
    notification_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    notif = db.get(Notification, notification_id)
    if not notif or notif.recipient_user_id != current_user.id:
        raise ProblemException(404, "Notification not found.", code="not_found")
    if notif.read_at is None:
        notif.read_at = utc_now()
        db.commit()
        db.refresh(notif)
    return _serialize_notification(notif)


@router.post("/opportunities/{opportunity_id}/announcements")
def send_announcement(
    opportunity_id: str,
    payload: AnnouncementRequest,
    current_user: User = Depends(require_roles("placement_officer", "university_admin", "recruiter")),
    institution: Institution = Depends(get_current_institution),
    db: Session = Depends(get_db),
):
    opp = get_scoped_opportunity(opportunity_id, current_user, db)

    recipient_user_ids: list[str] = []
    if payload.audience == "all_applicants":
        apps = db.scalars(
            select(Application).where(
                Application.opportunity_id == opp.id,
                Application.status != "withdrawn",
            )
        ).all()
        stu_ids = [a.student_id for a in apps]
        if stu_ids:
            students = db.scalars(select(StudentProfile).where(StudentProfile.id.in_(stu_ids))).all()
            recipient_user_ids = [s.user_id for s in students]
    else:
        crit_row = db.scalar(
            select(OpportunityCriteriaVersion).where(
                OpportunityCriteriaVersion.opportunity_id == opp.id,
                OpportunityCriteriaVersion.version == opp.current_criteria_version,
            )
        )
        criteria = crit_row.criteria_json if crit_row else {}
        students = db.scalars(select(StudentProfile).where(StudentProfile.institution_id == institution.id)).all()
        for stu in students:
            res = evaluate_eligibility(
                student_data=student_to_eval_dict(stu),
                criteria=criteria,
                criteria_version=opp.current_criteria_version,
                institution_scale=institution.cgpa_scale,
            )
            if res["status"] == "eligible":
                recipient_user_ids.append(stu.user_id)

    unique_recipients = sorted(set(recipient_user_ids))
    if payload.previewOnly:
        return {
            "previewOnly": True,
            "opportunityId": opp.id,
            "audience": payload.audience,
            "recipientCount": len(unique_recipients),
        }

    batch_id = new_id("ann")
    for uid in unique_recipients:
        create_notification(
            db,
            institution_id=institution.id,
            recipient_user_id=uid,
            event_type="opportunity_announcement",
            title=payload.title.strip(),
            body=payload.body.strip(),
            resource_type="opportunity",
            resource_id=opp.id,
            dedupe_key=f"ann:{batch_id}:{uid}",
        )

    record_audit_event(
        db,
        institution_id=institution.id,
        actor_user_id=current_user.id,
        action="opportunity.announcement_sent",
        resource_type="opportunity",
        resource_id=opp.id,
        after={"audience": payload.audience, "recipientCount": len(unique_recipients)},
    )
    db.commit()
    return {
        "previewOnly": False,
        "opportunityId": opp.id,
        "audience": payload.audience,
        "recipientCount": len(unique_recipients),
    }
