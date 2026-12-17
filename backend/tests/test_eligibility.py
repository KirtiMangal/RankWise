import pytest
from app.core.errors import ProblemException
from app.domain.eligibility import evaluate_eligibility, validate_criteria


def test_eligibility_all_pass():
    student = {
        "department": "Computer Science",
        "graduation_year": 2027,
        "cgpa": 8.2,
        "cgpa_scale": 10.0,
        "backlog_count": 0,
        "skills": ["Python", "SQL", "FastAPI"],
        "projects": [{"name": "App"}],
        "experience": [],
    }
    criteria = {
        "minimumCgpa": {"value": 7.5, "scale": 10.0},
        "allowedBranches": ["Computer Science", "Information Technology"],
        "graduationYears": [2027],
        "maximumBacklogs": 0,
        "requiredSkills": ["python", "sql"],
        "minimumProjectsCount": 1,
    }
    res = evaluate_eligibility(
        student_data=student,
        criteria=criteria,
        criteria_version=3,
        institution_scale=10.0,
    )
    assert res["status"] == "eligible"
    assert res["criteriaVersion"] == 3
    assert all(c["status"] == "pass" for c in res["checks"])


def test_missing_academic_input_produces_needs_review_not_pass():
    student = {
        "department": "Computer Science",
        "graduation_year": 2027,
        "cgpa": None,
        "cgpa_scale": None,
        "backlog_count": 0,
        "skills": ["Python"],
    }
    criteria = {
        "minimumCgpa": {"value": 7.0, "scale": 10.0},
        "allowedBranches": ["Computer Science"],
        "graduationYears": [2027],
        "maximumBacklogs": 0,
    }
    res = evaluate_eligibility(
        student_data=student,
        criteria=criteria,
        criteria_version=1,
        institution_scale=10.0,
    )
    assert res["status"] == "needs_review"
    cgpa_check = next(c for c in res["checks"] if c["key"] == "minimumCgpa")
    assert cgpa_check["status"] == "unknown"


def test_cgpa_scale_mismatch_produces_needs_review():
    student = {
        "department": "Computer Science",
        "graduation_year": 2027,
        "cgpa": 3.8,
        "cgpa_scale": 4.0,
        "backlog_count": 0,
        "skills": ["Python"],
    }
    criteria = {"minimumCgpa": {"value": 7.5, "scale": 10.0}}
    res = evaluate_eligibility(
        student_data=student,
        criteria=criteria,
        criteria_version=1,
        institution_scale=10.0,
    )
    assert res["status"] == "needs_review"
    assert res["checks"][0]["status"] == "unknown"


def test_ineligible_overrides_unknown():
    student = {
        "department": "Mechanical",
        "graduation_year": 2027,
        "cgpa": None,
        "cgpa_scale": None,
        "backlog_count": 0,
        "skills": [],
    }
    criteria = {
        "minimumCgpa": {"value": 7.5, "scale": 10.0},
        "allowedBranches": ["Computer Science"],
    }
    res = evaluate_eligibility(
        student_data=student,
        criteria=criteria,
        criteria_version=1,
        institution_scale=10.0,
    )
    assert res["status"] == "ineligible"


def test_validate_criteria_rejects_incompatible_scale():
    with pytest.raises(ProblemException) as exc:
        validate_criteria({"minimumCgpa": {"value": 3.5, "scale": 4.0}}, institution_scale=10.0)
    assert exc.value.status_code == 422
