from typing import Any
from sqlalchemy.orm import Session
from app.core.middleware import get_request_id
from app.models.models import AuditEvent


def record_audit_event(
    db: Session,
    *,
    institution_id: str,
    actor_user_id: str | None,
    action: str,
    resource_type: str,
    resource_id: str,
    before: dict[str, Any] | None = None,
    after: dict[str, Any] | None = None,
) -> AuditEvent:
    event = AuditEvent(
        institution_id=institution_id,
        actor_user_id=actor_user_id,
        action=action,
        resource_type=resource_type,
        resource_id=resource_id,
        before_json=before,
        after_json=after,
        request_id=get_request_id(),
    )
    db.add(event)
    return event
