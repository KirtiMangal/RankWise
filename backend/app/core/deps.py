from typing import Callable
from fastapi import Depends, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import select
from sqlalchemy.orm import Session
from app.core.database import get_db
from app.core.errors import ProblemException
from app.core.security import decode_access_token
from app.models.models import Institution, Opportunity, RecruiterAssignment, User

bearer_scheme = HTTPBearer(auto_error=False)


def get_current_user(
    request: Request,
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
    db: Session = Depends(get_db),
) -> User:
    token: str | None = None
    if credentials and credentials.scheme.lower() == "bearer":
        token = credentials.credentials
    elif "rankwise_session" in request.cookies:
        token = request.cookies.get("rankwise_session")

    if not token:
        raise ProblemException(401, "Authentication credentials are required.", code="authentication_required")

    payload = decode_access_token(token)
    if not payload or "sub" not in payload:
        raise ProblemException(401, "Invalid or expired authentication token.", code="authentication_required")

    user = db.get(User, payload["sub"])
    if not user or user.status != "active":
        raise ProblemException(401, "Account is inactive or unavailable.", code="authentication_required")

    return user


def get_current_institution(
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Institution:
    institution = db.get(Institution, user.institution_id)
    if not institution:
        raise ProblemException(403, "Institution scope is invalid.", code="forbidden")
    return institution


def require_roles(*allowed_roles: str) -> Callable[[User], User]:
    def _dependency(user: User = Depends(get_current_user)) -> User:
        if user.role not in allowed_roles:
            raise ProblemException(403, "You do not have permission for this action.", code="forbidden")
        return user

    return _dependency


def get_scoped_opportunity(
    opportunity_id: str,
    user: User,
    db: Session,
    *,
    require_write_access: bool = False,
) -> Opportunity:
    """Fetch an opportunity enforcing institution scope and recruiter assignment."""
    opp = db.get(Opportunity, opportunity_id)
    if not opp or opp.institution_id != user.institution_id:
        raise ProblemException(404, "Opportunity not found.", code="not_found")

    if user.role == "student":
        if require_write_access:
            raise ProblemException(403, "Students cannot modify opportunities.", code="forbidden")
        if opp.status != "published":
            raise ProblemException(404, "Opportunity not found.", code="not_found")
    elif user.role == "recruiter":
        assigned = db.scalar(
            select(RecruiterAssignment).where(
                RecruiterAssignment.recruiter_user_id == user.id,
                RecruiterAssignment.opportunity_id == opp.id,
            )
        )
        if not assigned:
            raise ProblemException(403, "Recruiter is not assigned to this opportunity.", code="forbidden")

    return opp


def get_assigned_opportunity_ids(user: User, db: Session) -> set[str]:
    if user.role != "recruiter":
        return set()
    rows = db.scalars(
        select(RecruiterAssignment.opportunity_id).where(RecruiterAssignment.recruiter_user_id == user.id)
    ).all()
    return set(rows)
