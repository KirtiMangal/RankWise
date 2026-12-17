import csv
from datetime import datetime, timedelta
import io
from fastapi import APIRouter, Depends, Response
from sqlalchemy import select
from sqlalchemy.orm import Session
from app.adapters.storage import LocalPrivateStorage
from app.core.config import get_settings
from app.core.database import get_db
from app.core.deps import get_current_institution, get_scoped_opportunity, require_roles
from app.core.errors import ProblemException
from app.core.security import create_signed_download_token, utc_now, verify_signed_download_token
from app.domain.analytics import compute_opportunity_funnel, compute_placement_analytics
from app.models.models import Application, ExportJob, Institution, Opportunity, StudentProfile, User
from app.schemas.schemas import ExportCreateRequest
from app.services.audit import record_audit_event

router = APIRouter(tags=["analytics-and-exports"])


@router.get("/analytics/placements")
def get_placement_analytics(
    department: str | None = None,
    graduationYear: int | None = None,
    periodStart: datetime | None = None,
    periodEnd: datetime | None = None,
    current_user: User = Depends(require_roles("placement_officer", "university_admin")),
    institution: Institution = Depends(get_current_institution),
    db: Session = Depends(get_db),
):
    students = db.scalars(select(StudentProfile).where(StudentProfile.institution_id == institution.id)).all()
    opps = db.scalars(select(Opportunity).where(Opportunity.institution_id == institution.id)).all()
    apps = db.scalars(select(Application).where(Application.institution_id == institution.id)).all()
    return compute_placement_analytics(
        institution=institution,
        students=students,
        opportunities=opps,
        applications=apps,
        department=department,
        graduation_year=graduationYear,
        period_start=periodStart,
        period_end=periodEnd,
    )


@router.get("/analytics/opportunities/{opportunity_id}")
def get_opportunity_analytics(
    opportunity_id: str,
    current_user: User = Depends(require_roles("placement_officer", "university_admin", "recruiter")),
    institution: Institution = Depends(get_current_institution),
    db: Session = Depends(get_db),
):
    opp = get_scoped_opportunity(opportunity_id, current_user, db)
    apps = db.scalars(select(Application).where(Application.opportunity_id == opp.id)).all()
    return compute_opportunity_funnel(institution=institution, opportunity=opp, applications=apps)


@router.post("/exports", status_code=201)
def create_export(
    payload: ExportCreateRequest,
    current_user: User = Depends(require_roles("placement_officer", "university_admin")),
    institution: Institution = Depends(get_current_institution),
    db: Session = Depends(get_db),
):
    buf = io.StringIO()
    writer = csv.writer(buf)

    if payload.exportType == "applications_roster":
        writer.writerow(["application_id", "opportunity_id", "student_id", "roll_number", "student_name", "department", "graduation_year", "cgpa", "status", "submitted_at"])
        stmt = select(Application).where(Application.institution_id == institution.id)
        if payload.opportunityId:
            stmt = stmt.where(Application.opportunity_id == payload.opportunityId)
        apps = db.scalars(stmt).all()
        for a in apps:
            snap = a.profile_snapshot_json or {}
            if payload.department and (snap.get("department") or "").lower() != payload.department.lower():
                continue
            if payload.graduationYear is not None and snap.get("graduationYear") != payload.graduationYear:
                continue
            writer.writerow([
                a.id,
                a.opportunity_id,
                a.student_id,
                snap.get("rollNumber", ""),
                snap.get("displayName", ""),
                snap.get("department", ""),
                snap.get("graduationYear", ""),
                snap.get("cgpa", ""),
                a.status,
                a.submitted_at.isoformat(),
            ])
    else:
        students = db.scalars(select(StudentProfile).where(StudentProfile.institution_id == institution.id)).all()
        opps = db.scalars(select(Opportunity).where(Opportunity.institution_id == institution.id)).all()
        apps = db.scalars(select(Application).where(Application.institution_id == institution.id)).all()
        report = compute_placement_analytics(
            institution=institution,
            students=students,
            opportunities=opps,
            applications=apps,
            department=payload.department,
            graduation_year=payload.graduationYear,
        )
        writer.writerow(["department", "total_students", "participating_students", "confirmed_placements"])
        for row in report["byDepartment"]:
            writer.writerow([row["department"], row["totalStudents"], row["participatingStudents"], row["confirmedPlacements"]])

    expires_at = utc_now() + timedelta(minutes=15)
    job = ExportJob(
        institution_id=institution.id,
        requested_by=current_user.id,
        export_type=payload.exportType,
        filters_json=payload.model_dump(exclude_none=True),
        status="completed",
        storage_key="",
        expires_at=expires_at,
    )
    db.add(job)
    db.flush()

    storage_key = f"exports/{institution.id}/{job.id}.csv"
    LocalPrivateStorage().save_bytes(storage_key, buf.getvalue().encode("utf-8"))
    job.storage_key = storage_key

    record_audit_event(
        db,
        institution_id=institution.id,
        actor_user_id=current_user.id,
        action="export.created",
        resource_type="export_job",
        resource_id=job.id,
        after={"exportType": payload.exportType, "filters": job.filters_json},
    )
    db.commit()
    db.refresh(job)
    return _serialize_export_job(job)


def _serialize_export_job(job: ExportJob) -> dict:
    token, ttl = create_signed_download_token("export", job.id)
    settings = get_settings()
    return {
        "id": job.id,
        "exportType": job.export_type,
        "status": job.status,
        "filters": job.filters_json,
        "downloadUrl": f"{settings.api_prefix}/exports/{job.id}/download?token={token}",
        "expiresInSeconds": ttl,
        "expiresAt": job.expires_at.isoformat().replace("+00:00", "Z"),
        "createdAt": job.created_at.isoformat().replace("+00:00", "Z"),
    }


@router.get("/exports/{export_id}")
def get_export(
    export_id: str,
    current_user: User = Depends(require_roles("placement_officer", "university_admin")),
    db: Session = Depends(get_db),
):
    job = db.get(ExportJob, export_id)
    if not job or job.institution_id != current_user.institution_id:
        raise ProblemException(404, "Export job not found.", code="not_found")
    return _serialize_export_job(job)


@router.get("/exports/{export_id}/download")
def download_export(
    export_id: str,
    token: str,
    db: Session = Depends(get_db),
):
    if not verify_signed_download_token("export", export_id, token):
        raise ProblemException(401, "Invalid or expired download token.", code="authentication_required")
    job = db.get(ExportJob, export_id)
    if not job or not job.storage_key:
        raise ProblemException(404, "Export not found.", code="not_found")
    exp = job.expires_at
    if exp.tzinfo is None:
        from datetime import timezone
        exp = exp.replace(tzinfo=timezone.utc)
    if utc_now() > exp:
        raise ProblemException(410, "Export link has expired.", code="opportunity_closed")
    content = LocalPrivateStorage().read_bytes(job.storage_key)
    return Response(
        content=content,
        media_type="text/csv",
        headers={"Content-Disposition": f'attachment; filename="rankwise-{job.export_type}-{job.id}.csv"'},
    )
