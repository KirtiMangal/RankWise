from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.orm import Session
from app.adapters.ai import AI_NOTICE, get_ai_adapter
from app.adapters.storage import LocalPrivateStorage
from app.core.database import get_db
from app.core.deps import get_current_institution, get_current_user, get_scoped_opportunity, require_roles
from app.core.errors import ProblemException
from app.core.security import utc_now
from app.domain.eligibility import evaluate_eligibility
from app.domain.redaction import serialize_student_for_role, student_to_eval_dict
from app.models.models import (
    Application,
    Institution,
    OpportunityCriteriaVersion,
    ResumeAnalysisJob,
    ResumeFile,
    StudentProfile,
    User,
)
from app.schemas.schemas import MatchSummaryRequest

router = APIRouter(tags=["ai-assistance"])


def _serialize_analysis_job(job: ResumeAnalysisJob) -> dict:
    return {
        "jobId": job.id,
        "studentId": job.student_id,
        "resumeId": job.resume_id,
        "status": job.status,
        "generated": job.generated,
        "modelProvider": job.model_provider,
        "createdAt": job.created_at.isoformat().replace("+00:00", "Z"),
        "suggestions": job.suggestions_json,
        "notice": job.notice,
    }


@router.post("/students/{student_id}/resume-analysis", status_code=201)
def create_resume_analysis(
    student_id: str,
    current_user: User = Depends(require_roles("student", "placement_officer", "university_admin")),
    db: Session = Depends(get_db),
):
    ai_adapter = get_ai_adapter()
    if ai_adapter is None:
        raise ProblemException(
            503,
            "AI assistance is disabled. Core profile and application workflows remain available.",
            code="ai_disabled",
        )

    student = db.get(StudentProfile, student_id)
    if not student or student.institution_id != current_user.institution_id:
        raise ProblemException(404, "Student not found.", code="not_found")
    if current_user.role == "student" and student.user_id != current_user.id:
        raise ProblemException(403, "Students can only analyze their own resume.", code="forbidden")
    if not student.active_resume_id:
        raise ProblemException(422, "Upload and complete a resume before requesting analysis.", code="validation_failed")

    res_file = db.get(ResumeFile, student.active_resume_id)
    if not res_file:
        raise ProblemException(404, "Active resume file not found.", code="not_found")

    raw_bytes = LocalPrivateStorage().read_bytes(res_file.storage_key)
    resume_text = raw_bytes.decode("utf-8", errors="ignore")
    suggestions = ai_adapter.parse_resume(resume_text=resume_text, existing_skills=student.skills or [])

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
    db.commit()
    db.refresh(job)
    return _serialize_analysis_job(job)


@router.get("/resume-analysis/{job_id}")
def get_resume_analysis(
    job_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    job = db.get(ResumeAnalysisJob, job_id)
    if not job or job.institution_id != current_user.institution_id:
        raise ProblemException(404, "Resume analysis job not found.", code="not_found")

    if current_user.role == "student":
        student = db.scalar(select(StudentProfile).where(StudentProfile.user_id == current_user.id))
        if not student or job.student_id != student.id:
            raise ProblemException(403, "Forbidden.", code="forbidden")
    elif current_user.role not in {"placement_officer", "university_admin"}:
        raise ProblemException(403, "Forbidden.", code="forbidden")

    return _serialize_analysis_job(job)


@router.post("/opportunities/{opportunity_id}/match-summary")
def generate_match_summary(
    opportunity_id: str,
    payload: MatchSummaryRequest,
    current_user: User = Depends(require_roles("recruiter", "placement_officer", "university_admin")),
    institution: Institution = Depends(get_current_institution),
    db: Session = Depends(get_db),
):
    ai_adapter = get_ai_adapter()
    if ai_adapter is None:
        raise ProblemException(
            503,
            "AI assistance is disabled. Core candidate review workflows remain available.",
            code="ai_disabled",
        )

    opp = get_scoped_opportunity(opportunity_id, current_user, db)
    crit_row = db.scalar(
        select(OpportunityCriteriaVersion).where(
            OpportunityCriteriaVersion.opportunity_id == opp.id,
            OpportunityCriteriaVersion.version == opp.current_criteria_version,
        )
    )
    criteria = crit_row.criteria_json if crit_row else {}

    student: StudentProfile | None = None
    if payload.applicationId:
        app_obj = db.get(Application, payload.applicationId)
        if not app_obj or app_obj.opportunity_id != opp.id:
            raise ProblemException(404, "Application not found for this opportunity.", code="not_found")
        student = db.get(StudentProfile, app_obj.student_id)
    elif payload.studentId:
        student = db.get(StudentProfile, payload.studentId)
    else:
        raise ProblemException(422, "Provide either applicationId or studentId.", code="validation_failed")

    if not student or student.institution_id != institution.id:
        raise ProblemException(404, "Student not found.", code="not_found")

    eligibility = evaluate_eligibility(
        student_data=student_to_eval_dict(student),
        criteria=criteria,
        criteria_version=opp.current_criteria_version,
        institution_scale=institution.cgpa_scale,
    )
    redacted_profile = serialize_student_for_role(student, role=current_user.role, institution=institution)
    summary = ai_adapter.match_summary(
        student_profile=redacted_profile,
        criteria=criteria,
        eligibility_result=eligibility,
    )
    return {
        "opportunityId": opp.id,
        "studentId": student.id,
        "criteriaVersion": opp.current_criteria_version,
        "eligibility": eligibility,
        **summary,
    }
