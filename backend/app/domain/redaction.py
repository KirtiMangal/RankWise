from typing import Any
from app.models.models import Application, Institution, StudentProfile


def student_to_eval_dict(student: StudentProfile) -> dict[str, Any]:
    return {
        "department": student.department,
        "graduation_year": student.graduation_year,
        "cgpa": student.cgpa,
        "cgpa_scale": student.cgpa_scale,
        "backlog_count": student.backlog_count,
        "skills": student.skills or [],
        "projects": student.projects or [],
        "experience": student.experience or [],
    }


def serialize_student_for_role(
    student: StudentProfile,
    *,
    role: str,
    institution: Institution,
) -> dict[str, Any]:
    """Return only the student profile fields permitted for the caller's role."""
    full_payload: dict[str, Any] = {
        "id": student.id,
        "userId": student.user_id,
        "institutionId": student.institution_id,
        "rollNumber": student.roll_number,
        "displayName": student.display_name,
        "department": student.department,
        "graduationYear": student.graduation_year,
        "cgpa": student.cgpa,
        "cgpaScale": student.cgpa_scale,
        "backlogCount": student.backlog_count,
        "academicSource": student.academic_source,
        "academicUpdatedAt": student.academic_updated_at.isoformat().replace("+00:00", "Z")
        if student.academic_updated_at
        else None,
        "skills": student.skills or [],
        "projects": student.projects or [],
        "experience": student.experience or [],
        "activeResumeId": student.active_resume_id,
        "version": student.version,
        "completeness": compute_profile_completeness(student),
    }

    if role in {"student", "placement_officer", "university_admin"}:
        return full_payload

    # Recruiter: expose only institution-configured permitted fields plus ID/displayName
    allowed = set((institution.policy_config or {}).get("recruiter_visible_fields") or [])
    always_included = {"id", "displayName"}
    filtered = {k: v for k, v in full_payload.items() if k in always_included or k in allowed}
    return filtered


def compute_profile_completeness(student: StudentProfile) -> dict[str, Any]:
    checks = {
        "academicRecord": student.cgpa is not None and student.department is not None and student.graduation_year is not None,
        "skills": len(student.skills or []) > 0,
        "projects": len(student.projects or []) > 0,
        "resume": bool(student.active_resume_id),
    }
    completed = sum(1 for v in checks.values() if v)
    return {
        "percent": int(round((completed / len(checks)) * 100)),
        "checks": checks,
    }


def serialize_application_for_role(
    app_obj: Application,
    *,
    role: str,
    opportunity_title: str | None = None,
    company_name: str | None = None,
    student_display_name: str | None = None,
    include_details: bool = False,
) -> dict[str, Any]:
    """Serialize an Application while stripping private review notes for students."""
    payload: dict[str, Any] = {
        "id": app_obj.id,
        "opportunityId": app_obj.opportunity_id,
        "opportunityTitle": opportunity_title,
        "companyName": company_name,
        "studentId": app_obj.student_id,
        "studentDisplayName": student_display_name or (app_obj.profile_snapshot_json or {}).get("displayName"),
        "status": app_obj.status,
        "criteriaVersion": app_obj.criteria_version,
        "eligibilitySnapshot": app_obj.eligibility_snapshot_json,
        "acknowledgementVersion": app_obj.acknowledgement_version,
        "resumeIdSnapshot": app_obj.resume_id_snapshot,
        "version": app_obj.version,
        "submittedAt": app_obj.submitted_at.isoformat().replace("+00:00", "Z"),
        "updatedAt": app_obj.updated_at.isoformat().replace("+00:00", "Z"),
    }

    if include_details:
        payload["profileSnapshot"] = app_obj.profile_snapshot_json
        payload["timeline"] = [
            {
                "id": t.id,
                "fromStatus": t.from_status,
                "toStatus": t.to_status,
                "actorUserId": t.actor_user_id,
                "reason": t.reason,
                "createdAt": t.created_at.isoformat().replace("+00:00", "Z"),
            }
            for t in app_obj.transitions
        ]
        # Crucial privacy/contract invariant: NEVER return private review_team notes to students
        if role in {"placement_officer", "recruiter", "university_admin"}:
            payload["notes"] = [
                {
                    "id": n.id,
                    "authorUserId": n.author_user_id,
                    "visibility": n.visibility,
                    "body": n.body,
                    "createdAt": n.created_at.isoformat().replace("+00:00", "Z"),
                }
                for n in app_obj.notes
            ]

    return payload
