from sqlalchemy import select
from sqlalchemy.orm import Session
from app.adapters.email import ConsoleEmailAdapter
from app.models.models import Notification, User

_email_adapter = ConsoleEmailAdapter()


def create_notification(
    db: Session,
    *,
    institution_id: str,
    recipient_user_id: str,
    event_type: str,
    title: str,
    body: str,
    resource_type: str | None = None,
    resource_id: str | None = None,
    dedupe_key: str | None = None,
    send_email: bool = False,
) -> Notification | None:
    """Create an in-app notification safely avoiding duplicates via dedupe_key."""
    if dedupe_key:
        existing = db.scalar(
            select(Notification).where(
                Notification.recipient_user_id == recipient_user_id,
                Notification.dedupe_key == dedupe_key,
            )
        )
        if existing:
            return existing

    notif = Notification(
        institution_id=institution_id,
        recipient_user_id=recipient_user_id,
        event_type=event_type,
        title=title,
        body=body,
        resource_type=resource_type,
        resource_id=resource_id,
        dedupe_key=dedupe_key,
    )
    db.add(notif)

    if send_email:
        recipient = db.get(User, recipient_user_id)
        if recipient and recipient.status == "active":
            _email_adapter.send(
                recipient_email=recipient.email,
                subject=title,
                body=body,
            )

    return notif
