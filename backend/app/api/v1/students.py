import csv
import io
from fastapi import APIRouter, Depends, File, Request, Response, UploadFile
from sqlalchemy import select
from sqlalchemy.orm import Session
from app.adapters.ai import AI_NOTICE, get_ai_adapter
from app.adapters.storage import LocalPrivateStorage, validate_resume_metadata
from app.core.config import get_settings
from app.core.database import get_db
from app.core.deps import get_current_institution, get_current_user, require_roles
from app.core.errors import ProblemException
from app.core.pagination import clamp_limit, decode_cursor, paginate_items
from app.core.security import create_signed_download_token, hash_password, utc_now, verify_signed_download_token
from app.domain.redaction import serialize_student_for_role
from app.models.models import (
    Application,
    Institution,
    RecruiterAssignment,
    ResumeAnalysisJob,
    ResumeFile,
    StudentImportJob,
    StudentProfile,
    User,
)
from app.schemas.schemas import (
    ResumeUploadCompleteRequest,
    ResumeUploadInitRequest,
    StudentUpdateRequest,
)
from app.services.audit import record_audit_event

router = APIRouter(tags=["students"])


def _can_recruiter_view_student(db: Session, recruiter_user_id: str, student_id: str) -> bool:
    stmt = (
        select(Application.id)
        .join(RecruiterAssignment, RecruiterAssignment.opportunity_id == Application.opportunity_id)
        .where(
            RecruiterAssignment.recruiter_user_id == recruiter_user_id,
            Application.student_id == student_id,
        )
    )
    return db.scalar(stmt) is not None


@router.get("/students")
def list_students(
    limit: int | None = None,
    cursor: str | None = None,
    department: str | None = None,
    graduationYear: int | None = None,
    q: str | None = None,
    current_user: User = Depends(require_roles("placement_officer", "university_admin")),
    institution: Institution = Depends(get_current_institution),
    db: Session = Depends(get_db),
):
    page_limit = clamp_limit(limit)
    offset = decode_cursor(cursor)

    stmt = (
        select(StudentProfile)
        .where(StudentProfile.institution_id == current_user.institution_id)
        .order_by(StudentProfile.roll_number, StudentProfile.id)
    )
    if department:
        stmt = stmt.where(StudentProfile.department == department)
    if graduationYear is not None:
        stmt = stmt.where(StudentProfile.graduation_year == graduationYear)

    students = db.scalars(stmt).all()
    if q:
        q_low = q.strip().lower()
        students = [
            s
            for s in students
            if q_low in s.display_name.lower()
            or q_low in s.roll_number.lower()
            or any(q_low in sk.lower() for sk in (s.skills or []))
        ]

    page, next_cursor = paginate_items(students, page_limit, offset)
    return {
        "items": [serialize_student_for_role(s, role=current_user.role, institution=institution) for s in page],
        "nextCursor": next_cursor,
    }


@router.post("/students/imports", status_code=201)
async def import_students_csv(
    file: UploadFile = File(...),
    current_user: User = Depends(require_roles("placement_officer", "university_admin")),
    institution: Institution = Depends(get_current_institution),
    db: Session = Depends(get_db),
):
    raw_bytes = await file.read()
    try:
        text = raw_bytes.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise ProblemException(422, "CSV must be UTF-8 encoded.", code="validation_failed") from exc

    reader = csv.DictReader(io.StringIO(text))
    if not reader.fieldnames:
        raise ProblemException(422, "CSV header row is missing.", code="validation_failed")

    required_cols = {"roll_number", "email", "display_name"}
    missing_cols = required_cols - {c.strip() for c in reader.fieldnames if c}
    if missing_cols:
        raise ProblemException(
            422,
            f"Missing required CSV columns: {', '.join(sorted(missing_cols))}.",
            code="validation_failed",
        )

    total_rows = 0
    created_count = 0
    updated_count = 0
    failed_count = 0
    errors: list[dict] = []

    for row_num, raw_row in enumerate(reader, start=2):
        total_rows += 1
        row = {k.strip(): (v.strip() if v is not None else "") for k, v in raw_row.items() if k}
        roll_number = row.get("roll_number", "")
        email = row.get("email", "").lower()
        display_name = row.get("display_name", "")

        if not roll_number or not email or not display_name:
            failed_count += 1
            errors.append({
                "row": row_num,
                "rollNumber": roll_number or None,
                "message": "roll_number, email, and display_name are required.",
            })
            continue

        # Parse optional academic fields safely
        try:
            grad_year = int(row["graduation_year"]) if row.get("graduation_year") else None
            cgpa = float(row["cgpa"]) if row.get("cgpa") else None
            cgpa_scale = float(row["cgpa_scale"]) if row.get("cgpa_scale") else (institution.cgpa_scale if cgpa is not None else None)
            backlogs = int(row["backlog_count"]) if row.get("backlog_count") else None
        except ValueError:
            failed_count += 1
            errors.append({
                "row": row_num,
                "rollNumber": roll_number,
                "message": "Invalid numeric value in graduation_year, cgpa, cgpa_scale, or backlog_count.",
            })
            continue

        if cgpa is not None and (cgpa < 0 or (cgpa_scale is not None and cgpa > cgpa_scale)):
            failed_count += 1
            errors.append({
                "row": row_num,
                "rollNumber": roll_number,
                "message": f"CGPA {cgpa} is out of bounds for scale {cgpa_scale}.",
            })
            continue

        if backlogs is not None and backlogs < 0:
            failed_count += 1
            errors.append({
                "row": row_num,
                "rollNumber": roll_number,
                "message": "backlog_count cannot be negative.",
            })
            continue

        department = row.get("department") or None
        source = row.get("academic_source") or "csv_import"
        now = utc_now()

        existing_student = db.scalar(
            select(StudentProfile).where(
                StudentProfile.institution_id == institution.id,
                StudentProfile.roll_number == roll_number,
            )
        )

        if existing_student:
            existing_student.display_name = display_name
            if department is not None:
                existing_student.department = department
            if grad_year is not None:
                existing_student.graduation_year = grad_year
            if cgpa is not None:
                existing_student.cgpa = cgpa
                existing_student.cgpa_scale = cgpa_scale
            if backlogs is not None:
                existing_student.backlog_count = backlogs
            existing_student.academic_source = source
            existing_student.academic_updated_at = now
            updated_count += 1
        else:
            existing_user = db.scalar(
                select(User).where(User.institution_id == institution.id, User.email == email)
            )
            if existing_user:
                user_obj = existing_user
            else:
                default_pw = row.get("initial_password") or "RankWise#2026"
                user_obj = User(
                    institution_id=institution.id,
                    email=email,
                    display_name=display_name,
                    role="student",
                    status="active",
                    password_hash=hash_password(default_pw),
                )
                db.add(user_obj)
                db.flush()

            student = StudentProfile(
                institution_id=institution.id,
                user_id=user_obj.id,
                roll_number=roll_number,
                display_name=display_name,
                department=department,
                graduation_year=grad_year,
                cgpa=cgpa,
                cgpa_scale=cgpa_scale,
                backlog_count=backlogs,
                academic_source=source,
                academic_updated_at=now,
            )
            db.add(student)
            created_count += 1

    import_job = StudentImportJob(
        institution_id=institution.id,
        owner_user_id=current_user.id,
        status="completed",
        total_rows=total_rows,
        created_count=created_count,
        updated_count=updated_count,
        failed_count=failed_count,
        errors_json=errors,
        completed_at=utc_now(),
    )
    db.add(import_job)
    db.flush()

    record_audit_event(
        db,
        institution_id=institution.id,
        actor_user_id=current_user.id,
        action="students.imported",
        resource_type="student_import_job",
        resource_id=import_job.id,
        after={
            "totalRows": total_rows,
            "createdCount": created_count,
            "updatedCount": updated_count,
            "failedCount": failed_count,
        },
    )
    db.commit()
    db.refresh(import_job)
    return _serialize_import_job(import_job)


def _serialize_import_job(job: StudentImportJob) -> dict:
    return {
        "id": job.id,
        "ownerUserId": job.owner_user_id,
        "status": job.status,
        "totalRows": job.total_rows,
        "createdCount": job.created_count,
        "updatedCount": job.updated_count,
        "failedCount": job.failed_count,
        "errors": job.errors_json,
        "createdAt": job.created_at.isoformat().replace("+00:00", "Z"),
        "completedAt": job.completed_at.isoformat().replace("+00:00", "Z") if job.completed_at else None,
    }


@router.get("/students/imports/{import_id}")
def get_import_job(
    import_id: str,
    current_user: User = Depends(require_roles("placement_officer", "university_admin")),
    db: Session = Depends(get_db),
):
    job = db.get(StudentImportJob, import_id)
    if not job or job.institution_id != current_user.institution_id:
        raise ProblemException(404, "Import job not found.", code="not_found")
    return _serialize_import_job(job)


@router.get("/students/{student_id}")
def get_student(
    student_id: str,
    current_user: User = Depends(get_current_user),
    institution: Institution = Depends(get_current_institution),
    db: Session = Depends(get_db),
):
    student = db.get(StudentProfile, student_id)
    if not student or student.institution_id != current_user.institution_id:
        raise ProblemException(404, "Student not found.", code="not_found")

    if current_user.role == "student" and student.user_id != current_user.id:
        raise ProblemException(403, "You may only access your own student profile.", code="forbidden")
    if current_user.role == "recruiter" and not _can_recruiter_view_student(db, current_user.id, student.id):
        raise ProblemException(403, "Student is outside your assigned opportunities.", code="forbidden")

    return serialize_student_for_role(student, role=current_user.role, institution=institution)


@router.patch("/students/{student_id}")
def update_student(
    student_id: str,
    payload: StudentUpdateRequest,
    current_user: User = Depends(get_current_user),
    institution: Institution = Depends(get_current_institution),
    db: Session = Depends(get_db),
):
    student = db.get(StudentProfile, student_id)
    if not student or student.institution_id != current_user.institution_id:
        raise ProblemException(404, "Student not found.", code="not_found")

    if current_user.role == "student":
        if student.user_id != current_user.id:
            raise ProblemException(403, "You may only update your own profile.", code="forbidden")
        academic_fields_attempted = any(
            v is not None
            for v in (
                payload.department,
                payload.graduationYear,
                payload.cgpa,
                payload.cgpaScale,
                payload.backlogCount,
                payload.academicSource,
            )
        )
        if academic_fields_attempted:
            raise ProblemException(
                403,
                "Authoritative academic fields cannot be modified by students.",
                code="forbidden",
            )
    elif current_user.role not in {"placement_officer", "university_admin"}:
        raise ProblemException(403, "Recruiters cannot modify student profiles.", code="forbidden")

    if payload.expectedVersion is not None and payload.expectedVersion != student.version:
        raise ProblemException(409, "Student profile was modified concurrently.", code="conflict")

    if payload.skills is not None:
        student.skills = [s.strip() for s in payload.skills if s.strip()]
    if payload.projects is not None:
        student.projects = [p.model_dump() for p in payload.projects]
    if payload.experience is not None:
        student.experience = [e.model_dump() for e in payload.experience]

    # Staff-only academic updates
    if current_user.role in {"placement_officer", "university_admin"}:
        academic_changed = False
        if payload.department is not None:
            student.department = payload.department.strip()
            academic_changed = True
        if payload.graduationYear is not None:
            student.graduation_year = payload.graduationYear
            academic_changed = True
        if payload.cgpa is not None:
            scale = payload.cgpaScale or student.cgpa_scale or institution.cgpa_scale
            if payload.cgpa < 0 or payload.cgpa > scale:
                raise ProblemException(422, f"CGPA must be between 0 and {scale}.", code="validation_failed")
            student.cgpa = payload.cgpa
            student.cgpa_scale = scale
            academic_changed = True
        elif payload.cgpaScale is not None:
            student.cgpa_scale = payload.cgpaScale
            academic_changed = True
        if payload.backlogCount is not None:
            if payload.backlogCount < 0:
                raise ProblemException(422, "Backlog count cannot be negative.", code="validation_failed")
            student.backlog_count = payload.backlogCount
            academic_changed = True
        if academic_changed:
            student.academic_source = payload.academicSource or "staff_update"
            student.academic_updated_at = utc_now()

    student.version += 1
    db.commit()
    db.refresh(student)
    return serialize_student_for_role(student, role=current_user.role, institution=institution)


@router.post("/students/{student_id}/resume-upload", status_code=201)
async def init_or_upload_resume(
    student_id: str,
    request: Request,
    file: UploadFile | None = File(default=None),
    current_user: User = Depends(require_roles("student")),
    db: Session = Depends(get_db),
):
    student = db.get(StudentProfile, student_id)
    if not student or student.institution_id != current_user.institution_id or student.user_id != current_user.id:
        raise ProblemException(403, "You may only upload your own resume.", code="forbidden")

    storage = LocalPrivateStorage()
    settings = get_settings()

    if file is not None:
        raw_bytes = await file.read()
        filename = file.filename or "resume.pdf"
        mime_type = file.content_type or "application/pdf"
        validate_resume_metadata(filename, mime_type, len(raw_bytes))

        res_file = ResumeFile(
            institution_id=student.institution_id,
            student_id=student.id,
            storage_key="",
            original_filename=filename,
            mime_type=mime_type,
            size_bytes=len(raw_bytes),
            scan_status="clean",
            status="pending",
        )
        db.add(res_file)
        db.flush()
        storage_key = f"resumes/{student.institution_id}/{student.id}/{res_file.id}_{filename.replace('/', '_')}"
        storage.save_bytes(storage_key, raw_bytes)
        res_file.storage_key = storage_key
        db.commit()
        return {
            "resumeId": res_file.id,
            "status": res_file.status,
            "originalFilename": res_file.original_filename,
            "sizeBytes": res_file.size_bytes,
            "maxBytes": settings.max_resume_bytes,
            "uploaded": True,
        }

    # JSON two-step init path
    body = await request.json()
    meta = ResumeUploadInitRequest.model_validate(body)
    validate_resume_metadata(meta.filename, meta.mimeType, meta.sizeBytes)
    res_file = ResumeFile(
        institution_id=student.institution_id,
        student_id=student.id,
        storage_key="",
        original_filename=meta.filename,
        mime_type=meta.mimeType,
        size_bytes=meta.sizeBytes,
        scan_status="pending",
        status="pending",
    )
    db.add(res_file)
    db.flush()
    res_file.storage_key = f"resumes/{student.institution_id}/{student.id}/{res_file.id}_{meta.filename.replace('/', '_')}"
    db.commit()
    return {
        "resumeId": res_file.id,
        "status": res_file.status,
        "uploadUrl": f"{settings.api_prefix}/resumes/{res_file.id}/upload",
        "maxBytes": settings.max_resume_bytes,
        "uploaded": False,
    }


@router.put("/resumes/{resume_id}/upload")
async def upload_resume_bytes(
    resume_id: str,
    file: UploadFile = File(...),
    current_user: User = Depends(require_roles("student")),
    db: Session = Depends(get_db),
):
    res_file = db.get(ResumeFile, resume_id)
    if not res_file or res_file.institution_id != current_user.institution_id:
        raise ProblemException(404, "Resume upload target not found.", code="not_found")
    student = db.get(StudentProfile, res_file.student_id)
    if not student or student.user_id != current_user.id:
        raise ProblemException(403, "Forbidden.", code="forbidden")

    raw_bytes = await file.read()
    validate_resume_metadata(res_file.original_filename, res_file.mime_type, len(raw_bytes))
    LocalPrivateStorage().save_bytes(res_file.storage_key, raw_bytes)
    res_file.size_bytes = len(raw_bytes)
    res_file.scan_status = "clean"
    db.commit()
    return {"resumeId": res_file.id, "uploaded": True, "sizeBytes": len(raw_bytes)}


@router.post("/students/{student_id}/resume-upload/complete")
def complete_resume_upload(
    student_id: str,
    payload: ResumeUploadCompleteRequest,
    current_user: User = Depends(require_roles("student")),
    db: Session = Depends(get_db),
):
    student = db.get(StudentProfile, student_id)
    if not student or student.institution_id != current_user.institution_id or student.user_id != current_user.id:
        raise ProblemException(403, "You may only complete your own resume upload.", code="forbidden")

    res_file = db.get(ResumeFile, payload.resumeId)
    if not res_file or res_file.student_id != student.id:
        raise ProblemException(404, "Resume file not found.", code="not_found")

    # Verify stored bytes exist
    raw_bytes = LocalPrivateStorage().read_bytes(res_file.storage_key)

    previous_active = db.scalars(
        select(ResumeFile).where(ResumeFile.student_id == student.id, ResumeFile.status == "active")
    ).all()
    for prev in previous_active:
        prev.status = "replaced"

    res_file.status = "active"
    res_file.scan_status = "clean"
    student.active_resume_id = res_file.id
    student.version += 1

    analysis_job_id: str | None = None
    if payload.initiateParsing:
        ai_adapter = get_ai_adapter()
        if ai_adapter is not None:
            decoded_text = raw_bytes.decode("utf-8", errors="ignore")
            suggestions = ai_adapter.parse_resume(resume_text=decoded_text, existing_skills=student.skills or [])
            job = ResumeAnalysisJob(
                institution_id=student.institution_id,
                student_id=student.id,
                resume_id=res_file.id,
                requested_by=current_user.id,
                status="completed",
                generated=True,
                model_provider=ai_adapter.provider_name,
                suggestions_json=suggestions,
                notice=AI_NOTICE,
                completed_at=utc_now(),
            )
            db.add(job)
            db.flush()
            analysis_job_id = job.id

    db.commit()
    return {
        "resumeId": res_file.id,
        "status": res_file.status,
        "activeResumeId": student.active_resume_id,
        "analysisJobId": analysis_job_id,
    }


@router.get("/students/{student_id}/resume-download-url")
def get_resume_download_url(
    student_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    student = db.get(StudentProfile, student_id)
    if not student or student.institution_id != current_user.institution_id:
        raise ProblemException(404, "Student not found.", code="not_found")
    if current_user.role == "student" and student.user_id != current_user.id:
        raise ProblemException(403, "Forbidden.", code="forbidden")
    if current_user.role == "recruiter" and not _can_recruiter_view_student(db, current_user.id, student.id):
        raise ProblemException(403, "Forbidden.", code="forbidden")
    if not student.active_resume_id:
        raise ProblemException(404, "No active resume on file.", code="not_found")

    token, ttl = create_signed_download_token("resume", student.active_resume_id)
    settings = get_settings()
    return {
        "downloadUrl": f"{settings.api_prefix}/resumes/{student.active_resume_id}/download?token={token}",
        "expiresInSeconds": ttl,
    }


@router.get("/resumes/{resume_id}/download")
def download_resume(
    resume_id: str,
    token: str,
    db: Session = Depends(get_db),
):
    if not verify_signed_download_token("resume", resume_id, token):
        raise ProblemException(401, "Invalid or expired download token.", code="authentication_required")
    res_file = db.get(ResumeFile, resume_id)
    if not res_file:
        raise ProblemException(404, "Resume not found.", code="not_found")
    content = LocalPrivateStorage().read_bytes(res_file.storage_key)
    return Response(
        content=content,
        media_type=res_file.mime_type,
        headers={"Content-Disposition": f'attachment; filename="{res_file.original_filename}"'},
    )
