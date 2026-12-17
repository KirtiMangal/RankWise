from collections import Counter
from datetime import datetime, timezone
from typing import Any
from app.models.models import Application, Institution, Opportunity, StudentProfile

METRIC_DEFINITION_VERSION = "2026-12-v1"


def compute_placement_analytics(
    *,
    institution: Institution,
    students: list[StudentProfile],
    opportunities: list[Opportunity],
    applications: list[Application],
    department: str | None = None,
    graduation_year: int | None = None,
    period_start: datetime | None = None,
    period_end: datetime | None = None,
) -> dict[str, Any]:
    """Compute transparent aggregate placement metrics with explicit definitions."""
    confirmed_statuses = set((institution.policy_config or {}).get("confirmed_placement_statuses") or ["hired"])

    filtered_students = [
        s
        for s in students
        if (not department or (s.department or "").lower() == department.lower())
        and (graduation_year is None or s.graduation_year == graduation_year)
    ]
    student_ids = {s.id for s in filtered_students}

    filtered_apps = [
        a
        for a in applications
        if a.student_id in student_ids
        and (period_start is None or a.submitted_at >= period_start)
        and (period_end is None or a.submitted_at <= period_end)
    ]

    stage_counts = Counter(a.status for a in filtered_apps)
    participating_students = {a.student_id for a in filtered_apps if a.status != "withdrawn"}
    offered_students = {a.student_id for a in filtered_apps if a.status == "offer"}
    confirmed_placed_students = {a.student_id for a in filtered_apps if a.status in confirmed_statuses}

    total_students = len(filtered_students)
    placement_rate = round((len(confirmed_placed_students) / total_students) * 100, 2) if total_students else 0.0

    # Department breakdown
    dept_buckets: dict[str, dict[str, Any]] = {}
    student_by_id = {s.id: s for s in filtered_students}
    for s in filtered_students:
        d_name = s.department or "Unspecified"
        dept_buckets.setdefault(d_name, {"department": d_name, "students": 0, "applicants": set(), "placed": set()})
        dept_buckets[d_name]["students"] += 1

    for a in filtered_apps:
        stu = student_by_id.get(a.student_id)
        if not stu:
            continue
        d_name = stu.department or "Unspecified"
        if a.status != "withdrawn":
            dept_buckets[d_name]["applicants"].add(a.student_id)
        if a.status in confirmed_statuses:
            dept_buckets[d_name]["placed"].add(a.student_id)

    by_department = [
        {
            "department": item["department"],
            "totalStudents": item["students"],
            "participatingStudents": len(item["applicants"]),
            "confirmedPlacements": len(item["placed"]),
        }
        for item in sorted(dept_buckets.values(), key=lambda x: x["department"])
    ]

    return {
        "asOf": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
        "metricDefinitionVersion": METRIC_DEFINITION_VERSION,
        "filters": {
            "department": department,
            "graduationYear": graduation_year,
            "periodStart": period_start.isoformat() if period_start else None,
            "periodEnd": period_end.isoformat() if period_end else None,
        },
        "definitions": {
            "denominator": "Total students in institution matching department and graduationYear filters.",
            "participatingStudents": "Distinct filtered students with at least one non-withdrawn application.",
            "offersIssued": "Applications currently in 'offer' stage (distinct from confirmed placements).",
            "confirmedPlacements": f"Distinct filtered students with an application in confirmed status: {sorted(confirmed_statuses)}.",
        },
        "counts": {
            "totalStudents": total_students,
            "totalOpportunities": len(opportunities),
            "publishedOpportunities": sum(1 for o in opportunities if o.status == "published"),
            "totalApplications": len(filtered_apps),
            "participatingStudents": len(participating_students),
            "offersIssued": len(offered_students),
            "confirmedPlacements": len(confirmed_placed_students),
            "placementRatePercent": placement_rate,
        },
        "byStage": dict(stage_counts),
        "byDepartment": by_department,
    }


def compute_opportunity_funnel(
    *,
    institution: Institution,
    opportunity: Opportunity,
    applications: list[Application],
) -> dict[str, Any]:
    confirmed_statuses = set((institution.policy_config or {}).get("confirmed_placement_statuses") or ["hired"])
    stage_counts = Counter(a.status for a in applications)
    active_count = sum(1 for a in applications if a.status != "withdrawn")
    return {
        "asOf": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
        "metricDefinitionVersion": METRIC_DEFINITION_VERSION,
        "opportunityId": opportunity.id,
        "companyName": opportunity.company_name,
        "title": opportunity.title,
        "filters": {"opportunityId": opportunity.id},
        "definitions": {
            "activeApplications": "All applications to this opportunity excluding withdrawn.",
            "confirmedPlacements": f"Applications in confirmed placement statuses: {sorted(confirmed_statuses)}.",
        },
        "counts": {
            "totalApplications": len(applications),
            "activeApplications": active_count,
            "offersStage": stage_counts.get("offer", 0),
            "confirmedPlacements": sum(1 for a in applications if a.status in confirmed_statuses),
        },
        "byStage": dict(stage_counts),
    }
