from datetime import datetime, timezone
from typing import Any
from app.core.errors import ProblemException


def validate_criteria(criteria: dict[str, Any], institution_scale: float) -> None:
    """Validate opportunity eligibility criteria structure and scale compatibility."""
    field_errors: list[dict[str, str]] = []

    min_cgpa = criteria.get("minimumCgpa")
    if min_cgpa is not None:
        if not isinstance(min_cgpa, dict):
            field_errors.append({"field": "criteria.minimumCgpa", "message": "Must be an object with value and scale."})
        else:
            val = min_cgpa.get("value")
            scale = min_cgpa.get("scale", institution_scale)
            if val is None or not isinstance(val, (int, float)):
                field_errors.append({"field": "criteria.minimumCgpa.value", "message": "Numeric value is required."})
            elif not isinstance(scale, (int, float)) or scale <= 0:
                field_errors.append({"field": "criteria.minimumCgpa.scale", "message": "Scale must be positive."})
            else:
                if abs(float(scale) - float(institution_scale)) > 1e-6:
                    field_errors.append({
                        "field": "criteria.minimumCgpa.scale",
                        "message": f"Scale {scale} does not match institution scale {institution_scale}.",
                    })
                if val < 0 or val > scale:
                    field_errors.append({
                        "field": "criteria.minimumCgpa.value",
                        "message": f"Value must be between 0 and {scale}.",
                    })

    max_backlogs = criteria.get("maximumBacklogs")
    if max_backlogs is not None and (not isinstance(max_backlogs, int) or max_backlogs < 0):
        field_errors.append({"field": "criteria.maximumBacklogs", "message": "Must be a non-negative integer."})

    grad_years = criteria.get("graduationYears")
    if grad_years is not None:
        if not isinstance(grad_years, list) or any(not isinstance(y, int) or y < 2000 or y > 2100 for y in grad_years):
            field_errors.append({"field": "criteria.graduationYears", "message": "Must be a list of valid years."})

    allowed_branches = criteria.get("allowedBranches")
    if allowed_branches is not None and not isinstance(allowed_branches, list):
        field_errors.append({"field": "criteria.allowedBranches", "message": "Must be a list of branch names."})

    req_skills = criteria.get("requiredSkills")
    if req_skills is not None and not isinstance(req_skills, list):
        field_errors.append({"field": "criteria.requiredSkills", "message": "Must be a list of skill names."})

    min_projects = criteria.get("minimumProjectsCount")
    if min_projects is not None and (not isinstance(min_projects, int) or min_projects < 0):
        field_errors.append({"field": "criteria.minimumProjectsCount", "message": "Must be a non-negative integer."})

    min_exp = criteria.get("minimumExperienceCount")
    if min_exp is not None and (not isinstance(min_exp, int) or min_exp < 0):
        field_errors.append({"field": "criteria.minimumExperienceCount", "message": "Must be a non-negative integer."})

    if field_errors:
        raise ProblemException(
            422,
            "Eligibility criteria validation failed.",
            code="validation_failed",
            field_errors=field_errors,
        )


def evaluate_eligibility(
    *,
    student_data: dict[str, Any],
    criteria: dict[str, Any],
    criteria_version: int,
    institution_scale: float,
    evaluated_at: datetime | None = None,
) -> dict[str, Any]:
    """Deterministically evaluate student eligibility with per-rule explanations.

    Missing or incompatible academic inputs produce `unknown` (never a silent pass)
    and aggregate to `needs_review` unless another criterion explicitly failed.
    """
    ts = (evaluated_at or datetime.now(timezone.utc)).isoformat().replace("+00:00", "Z")
    checks: list[dict[str, Any]] = []

    # 1. Minimum CGPA
    min_cgpa = criteria.get("minimumCgpa")
    if min_cgpa is not None:
        req_val = float(min_cgpa["value"])
        req_scale = float(min_cgpa.get("scale", institution_scale))
        stu_cgpa = student_data.get("cgpa")
        stu_scale = student_data.get("cgpa_scale")
        if stu_cgpa is None or stu_scale is None:
            checks.append({
                "key": "minimumCgpa",
                "status": "unknown",
                "actual": stu_cgpa,
                "required": req_val,
                "reason": "Student CGPA or scale is missing from academic records.",
            })
        elif abs(float(stu_scale) - req_scale) > 1e-6:
            checks.append({
                "key": "minimumCgpa",
                "status": "unknown",
                "actual": f"{stu_cgpa}/{stu_scale}",
                "required": f"{req_val}/{req_scale}",
                "reason": f"Student CGPA scale ({stu_scale}) does not match criteria scale ({req_scale}).",
            })
        elif float(stu_cgpa) >= req_val:
            checks.append({
                "key": "minimumCgpa",
                "status": "pass",
                "actual": float(stu_cgpa),
                "required": req_val,
                "reason": "CGPA meets minimum requirement.",
            })
        else:
            checks.append({
                "key": "minimumCgpa",
                "status": "fail",
                "actual": float(stu_cgpa),
                "required": req_val,
                "reason": f"CGPA {stu_cgpa} is below minimum {req_val}.",
            })

    # 2. Allowed Branches
    allowed_branches = criteria.get("allowedBranches")
    if allowed_branches:
        dept = student_data.get("department")
        normalized_allowed = {b.strip().lower(): b.strip() for b in allowed_branches if str(b).strip()}
        if not dept or not str(dept).strip():
            checks.append({
                "key": "branches",
                "status": "unknown",
                "actual": None,
                "required": list(normalized_allowed.values()),
                "reason": "Student department/branch is missing.",
            })
        elif str(dept).strip().lower() in normalized_allowed:
            checks.append({
                "key": "branches",
                "status": "pass",
                "actual": dept,
                "required": list(normalized_allowed.values()),
                "reason": "Branch is allowed.",
            })
        else:
            checks.append({
                "key": "branches",
                "status": "fail",
                "actual": dept,
                "required": list(normalized_allowed.values()),
                "reason": f"Branch '{dept}' is not in allowed branches.",
            })

    # 3. Graduation Years
    grad_years = criteria.get("graduationYears")
    if grad_years:
        stu_year = student_data.get("graduation_year")
        if stu_year is None:
            checks.append({
                "key": "graduationYears",
                "status": "unknown",
                "actual": None,
                "required": grad_years,
                "reason": "Student graduation year is missing.",
            })
        elif int(stu_year) in [int(y) for y in grad_years]:
            checks.append({
                "key": "graduationYears",
                "status": "pass",
                "actual": int(stu_year),
                "required": grad_years,
                "reason": "Graduation year matches.",
            })
        else:
            checks.append({
                "key": "graduationYears",
                "status": "fail",
                "actual": int(stu_year),
                "required": grad_years,
                "reason": f"Graduation year {stu_year} is not eligible.",
            })

    # 4. Maximum Backlogs
    max_backlogs = criteria.get("maximumBacklogs")
    if max_backlogs is not None:
        stu_backlogs = student_data.get("backlog_count")
        if stu_backlogs is None:
            checks.append({
                "key": "maximumBacklogs",
                "status": "unknown",
                "actual": None,
                "required": max_backlogs,
                "reason": "Student backlog count is missing.",
            })
        elif int(stu_backlogs) <= int(max_backlogs):
            checks.append({
                "key": "maximumBacklogs",
                "status": "pass",
                "actual": int(stu_backlogs),
                "required": max_backlogs,
                "reason": "Backlog count is within allowed limit.",
            })
        else:
            checks.append({
                "key": "maximumBacklogs",
                "status": "fail",
                "actual": int(stu_backlogs),
                "required": max_backlogs,
                "reason": f"Backlogs ({stu_backlogs}) exceed maximum ({max_backlogs}).",
            })

    # 5. Required Skills
    req_skills = criteria.get("requiredSkills")
    if req_skills:
        stu_skills = student_data.get("skills") or []
        stu_skill_set = {str(s).strip().lower() for s in stu_skills if str(s).strip()}
        missing = [s for s in req_skills if str(s).strip().lower() not in stu_skill_set]
        if not missing:
            checks.append({
                "key": "requiredSkills",
                "status": "pass",
                "actual": stu_skills,
                "required": req_skills,
                "reason": "All required skills are present on profile.",
            })
        else:
            checks.append({
                "key": "requiredSkills",
                "status": "fail",
                "actual": stu_skills,
                "required": req_skills,
                "reason": f"Missing required skills: {', '.join(missing)}.",
            })

    # 6. Optional Minimum Projects / Experience
    min_projects = criteria.get("minimumProjectsCount")
    if min_projects is not None:
        proj_count = len(student_data.get("projects") or [])
        passed = proj_count >= min_projects
        checks.append({
            "key": "minimumProjectsCount",
            "status": "pass" if passed else "fail",
            "actual": proj_count,
            "required": min_projects,
            "reason": "Project count meets requirement." if passed else f"Requires at least {min_projects} project(s).",
        })

    min_exp = criteria.get("minimumExperienceCount")
    if min_exp is not None:
        exp_count = len(student_data.get("experience") or [])
        passed = exp_count >= min_exp
        checks.append({
            "key": "minimumExperienceCount",
            "status": "pass" if passed else "fail",
            "actual": exp_count,
            "required": min_exp,
            "reason": "Experience count meets requirement." if passed else f"Requires at least {min_exp} experience entry.",
        })

    statuses = {c["status"] for c in checks}
    if "fail" in statuses:
        overall = "ineligible"
    elif "unknown" in statuses:
        overall = "needs_review"
    else:
        overall = "eligible"

    return {
        "status": overall,
        "criteriaVersion": criteria_version,
        "evaluatedAt": ts,
        "checks": checks,
    }
