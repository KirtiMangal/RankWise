from fastapi import APIRouter, Depends, Response
from sqlalchemy import select
from sqlalchemy.orm import Session
from app.core.database import get_db
from app.core.deps import get_current_institution, get_current_user, require_roles
from app.core.errors import ProblemException
from app.core.pagination import clamp_limit, decode_cursor, paginate_items
from app.core.security import create_access_token, hash_password, verify_password
from app.models.models import Institution, StudentProfile, User
from app.schemas.schemas import LoginRequest, UserCreateRequest, UserUpdateRequest
from app.services.audit import record_audit_event

router = APIRouter(tags=["auth-and-users"])


def _serialize_user(user: User, student_id: str | None = None) -> dict:
    return {
        "id": user.id,
        "institutionId": user.institution_id,
        "email": user.email,
        "displayName": user.display_name,
        "role": user.role,
        "status": user.status,
        "studentId": student_id,
        "createdAt": user.created_at.isoformat().replace("+00:00", "Z"),
    }


@router.post("/auth/login")
def login(payload: LoginRequest, response: Response, db: Session = Depends(get_db)):
    stmt = select(User).where(User.email == payload.email.strip().lower())
    if payload.institutionId:
        stmt = stmt.where(User.institution_id == payload.institutionId)
    users = db.scalars(stmt).all()

    matched_user: User | None = None
    for candidate in users:
        if verify_password(payload.password, candidate.password_hash):
            matched_user = candidate
            break

    if not matched_user:
        raise ProblemException(401, "Invalid email or password.", code="authentication_required")
    if matched_user.status != "active":
        raise ProblemException(403, "Account has been deactivated.", code="forbidden")

    token = create_access_token(
        subject=matched_user.id,
        institution_id=matched_user.institution_id,
        role=matched_user.role,
    )
    response.set_cookie(
        key="rankwise_session",
        value=token,
        httponly=True,
        samesite="lax",
        path="/",
    )

    student = db.scalar(select(StudentProfile).where(StudentProfile.user_id == matched_user.id))
    return {
        "accessToken": token,
        "tokenType": "Bearer",
        "user": _serialize_user(matched_user, student.id if student else None),
    }


@router.get("/me")
def get_me(
    user: User = Depends(get_current_user),
    institution: Institution = Depends(get_current_institution),
    db: Session = Depends(get_db),
):
    student = db.scalar(select(StudentProfile).where(StudentProfile.user_id == user.id))
    return {
        "user": _serialize_user(user, student.id if student else None),
        "institution": {
            "id": institution.id,
            "name": institution.name,
            "cgpaScale": institution.cgpa_scale,
            "allowedStages": institution.allowed_stages,
            "policyConfig": institution.policy_config,
        },
    }


@router.post("/auth/logout")
def logout(response: Response, _: User = Depends(get_current_user)):
    response.delete_cookie("rankwise_session", path="/")
    return {"status": "logged_out"}


@router.get("/users")
def list_users(
    limit: int | None = None,
    cursor: str | None = None,
    role: str | None = None,
    current_user: User = Depends(require_roles("university_admin", "placement_officer")),
    db: Session = Depends(get_db),
):
    page_limit = clamp_limit(limit)
    offset = decode_cursor(cursor)

    stmt = select(User).where(User.institution_id == current_user.institution_id).order_by(User.created_at, User.id)
    if role:
        stmt = stmt.where(User.role == role)
    users = db.scalars(stmt).all()
    page, next_cursor = paginate_items(users, page_limit, offset)

    return {
        "items": [_serialize_user(u) for u in page],
        "nextCursor": next_cursor,
    }


@router.post("/users", status_code=201)
def create_user(
    payload: UserCreateRequest,
    current_user: User = Depends(require_roles("university_admin")),
    db: Session = Depends(get_db),
):
    email_norm = payload.email.strip().lower()
    existing = db.scalar(
        select(User).where(
            User.institution_id == current_user.institution_id,
            User.email == email_norm,
        )
    )
    if existing:
        raise ProblemException(409, "A user with this email already exists in the institution.", code="conflict")

    user = User(
        institution_id=current_user.institution_id,
        email=email_norm,
        display_name=payload.displayName.strip(),
        role=payload.role,
        status="active",
        password_hash=hash_password(payload.password),
    )
    db.add(user)
    db.flush()

    record_audit_event(
        db,
        institution_id=current_user.institution_id,
        actor_user_id=current_user.id,
        action="user.created",
        resource_type="user",
        resource_id=user.id,
        after={"email": user.email, "role": user.role, "status": user.status},
    )
    db.commit()
    db.refresh(user)
    return _serialize_user(user)


@router.patch("/users/{user_id}")
def update_user(
    user_id: str,
    payload: UserUpdateRequest,
    current_user: User = Depends(require_roles("university_admin")),
    db: Session = Depends(get_db),
):
    target = db.get(User, user_id)
    if not target or target.institution_id != current_user.institution_id:
        raise ProblemException(404, "User not found.", code="not_found")

    before = {"role": target.role, "status": target.status, "displayName": target.display_name}
    if payload.role is not None:
        target.role = payload.role
    if payload.status is not None:
        target.status = payload.status
    if payload.displayName is not None:
        target.display_name = payload.displayName.strip()

    after = {"role": target.role, "status": target.status, "displayName": target.display_name}
    record_audit_event(
        db,
        institution_id=current_user.institution_id,
        actor_user_id=current_user.id,
        action="user.updated",
        resource_type="user",
        resource_id=target.id,
        before=before,
        after=after,
    )
    db.commit()
    db.refresh(target)
    return _serialize_user(target)
