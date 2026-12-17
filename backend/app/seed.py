from datetime import timedelta
from sqlalchemy import select
from sqlalchemy.orm import Session
from app.core.security import hash_password, utc_now
from app.domain.eligibility import evaluate_eligibility
from app.domain.redaction import serialize_student_for_role, student_to_eval_dict
from app.models.models import (
    Application,
    ApplicationNote,
    ApplicationTransition,
    DEFAULT_POLICY_CONFIG,
    DEFAULT_STAGES,
    Institution,
    Opportunity,
    OpportunityCriteriaVersion,
    RecruiterAssignment,
    StudentProfile,
    User,
)
from app.services.notifications import create_notification


def seed_demo_data(db: Session) -> None:
    """Idempotently seed a pilot university, four personas, opportunities, and sample applications."""
    existing_inst = db.scalar(select(Institution).limit(1))
    if existing_inst:
        return

    now = utc_now()
    inst = Institution(
        id="inst_northbridge",
        name="Northbridge Institute of Technology",
        cgpa_scale=10.0,
        cgpa_precision=2,
        allowed_stages=list(DEFAULT_STAGES),
        policy_config=dict(DEFAULT_POLICY_CONFIG),
    )
    db.add(inst)
    db.flush()

    pw = hash_password("RankWise#2026")

    admin_user = User(
        id="usr_admin_1",
        institution_id=inst.id,
        email="admin@northbridge.edu",
        display_name="Dr. Kavita Rao (Admin)",
        role="university_admin",
        status="active",
        password_hash=pw,
    )
    officer_user = User(
        id="usr_officer_1",
        institution_id=inst.id,
        email="placement@northbridge.edu",
        display_name="Rohan Mehta (Placement Officer)",
        role="placement_officer",
        status="active",
        password_hash=pw,
    )
    recruiter_1 = User(
        id="usr_rec_1",
        institution_id=inst.id,
        email="recruiter@northstar.io",
        display_name="Elena Vance (Northstar Labs)",
        role="recruiter",
        status="active",
        password_hash=pw,
    )
    recruiter_2 = User(
        id="usr_rec_2",
        institution_id=inst.id,
        email="talent@meridian.dev",
        display_name="Marcus Chen (Meridian Cloud)",
        role="recruiter",
        status="active",
        password_hash=pw,
    )
    stu_u1 = User(
        id="usr_stu_1",
        institution_id=inst.id,
        email="aarav@northbridge.edu",
        display_name="Aarav Sharma",
        role="student",
        status="active",
        password_hash=pw,
    )
    stu_u2 = User(
        id="usr_stu_2",
        institution_id=inst.id,
        email="diya@northbridge.edu",
        display_name="Diya Nair",
        role="student",
        status="active",
        password_hash=pw,
    )
    stu_u3 = User(
        id="usr_stu_3",
        institution_id=inst.id,
        email="kabir@northbridge.edu",
        display_name="Kabir Patel",
        role="student",
        status="active",
        password_hash=pw,
    )
    db.add_all([admin_user, officer_user, recruiter_1, recruiter_2, stu_u1, stu_u2, stu_u3])
    db.flush()

    stu1 = StudentProfile(
        id="stu_aarav",
        institution_id=inst.id,
        user_id=stu_u1.id,
        roll_number="NB2027CS001",
        display_name="Aarav Sharma",
        department="Computer Science",
        graduation_year=2027,
        cgpa=8.45,
        cgpa_scale=10.0,
        backlog_count=0,
        academic_source="sis_roster_import",
        academic_updated_at=now,
        skills=["Python", "SQL", "FastAPI", "React"],
        projects=[
            {"name": "Transit Analytics Dashboard", "summary": "Built real-time GTFS delay visualizer.", "skills": ["Python", "SQL"]}
        ],
        experience=[
            {"organization": "Campus Lab", "role": "Undergraduate Researcher", "duration": "3 months", "summary": "Data pipelines."}
        ],
    )
    stu2 = StudentProfile(
        id="stu_diya",
        institution_id=inst.id,
        user_id=stu_u2.id,
        roll_number="NB2027EC014",
        display_name="Diya Nair",
        department="Electronics",
        graduation_year=2027,
        cgpa=7.1,
        cgpa_scale=10.0,
        backlog_count=1,
        academic_source="sis_roster_import",
        academic_updated_at=now,
        skills=["Python", "Embedded C", "SQL"],
        projects=[{"name": "Sensor Mesh", "summary": "Low-power telemetry node.", "skills": ["Embedded C"]}],
        experience=[],
    )
    stu3 = StudentProfile(
        id="stu_kabir",
        institution_id=inst.id,
        user_id=stu_u3.id,
        roll_number="NB2027CS042",
        display_name="Kabir Patel",
        department="Computer Science",
        graduation_year=2027,
        cgpa=None,  # Missing academic field triggers needs_review
        cgpa_scale=None,
        backlog_count=0,
        academic_source="pending_registrar_sync",
        academic_updated_at=now,
        skills=["Python", "TypeScript", "Docker"],
        projects=[],
        experience=[],
    )
    db.add_all([stu1, stu2, stu3])
    db.flush()

    crit1_json = {
        "minimumCgpa": {"value": 7.5, "scale": 10.0},
        "allowedBranches": ["Computer Science", "Information Technology"],
        "graduationYears": [2027],
        "maximumBacklogs": 0,
        "requiredSkills": ["Python", "SQL"],
    }
    opp1 = Opportunity(
        id="opp_northstar_swe",
        institution_id=inst.id,
        company_name="Northstar Labs",
        title="Graduate Software Engineer",
        description="Build reliable backend services and data pipelines for campus & enterprise analytics.",
        locations=["Bengaluru", "Hybrid"],
        compensation_json={"ctcLpa": 14.5, "currency": "INR"},
        application_deadline=now + timedelta(days=21),
        contact_owner_id=officer_user.id,
        status="published",
        current_criteria_version=1,
        etag_version=1,
    )

    crit2_json = {
        "minimumCgpa": {"value": 6.5, "scale": 10.0},
        "allowedBranches": ["Computer Science", "Electronics", "Information Technology"],
        "graduationYears": [2027],
        "maximumBacklogs": 1,
        "requiredSkills": ["Python"],
    }
    opp2 = Opportunity(
        id="opp_meridian_cloud",
        institution_id=inst.id,
        company_name="Meridian Cloud",
        title="Site Reliability Engineer (Intern-to-Hire)",
        description="Maintain observability, CI/CD automation, and cloud infrastructure.",
        locations=["Hyderabad"],
        compensation_json={"ctcLpa": 12.0, "currency": "INR"},
        application_deadline=now + timedelta(days=14),
        contact_owner_id=officer_user.id,
        status="published",
        current_criteria_version=1,
        etag_version=1,
    )
    db.add_all([opp1, opp2])
    db.flush()

    db.add_all([
        OpportunityCriteriaVersion(opportunity_id=opp1.id, version=1, criteria_json=crit1_json, created_by=officer_user.id),
        OpportunityCriteriaVersion(opportunity_id=opp2.id, version=1, criteria_json=crit2_json, created_by=officer_user.id),
        RecruiterAssignment(institution_id=inst.id, recruiter_user_id=recruiter_1.id, opportunity_id=opp1.id),
        RecruiterAssignment(institution_id=inst.id, recruiter_user_id=recruiter_2.id, opportunity_id=opp2.id),
    ])
    db.flush()

    # Seed one active application for Aarav -> Northstar Labs in screening stage
    elig_snap = evaluate_eligibility(
        student_data=student_to_eval_dict(stu1),
        criteria=crit1_json,
        criteria_version=1,
        institution_scale=inst.cgpa_scale,
        evaluated_at=now - timedelta(days=2),
    )
    app1 = Application(
        id="app_demo_1",
        institution_id=inst.id,
        opportunity_id=opp1.id,
        student_id=stu1.id,
        status="screening",
        criteria_version=1,
        eligibility_snapshot_json=elig_snap,
        profile_snapshot_json=serialize_student_for_role(stu1, role="placement_officer", institution=inst),
        acknowledgement_version=DEFAULT_POLICY_CONFIG["acknowledgement_version"],
        version=2,
        submitted_at=now - timedelta(days=2),
    )
    db.add(app1)
    db.flush()

    db.add_all([
        ApplicationTransition(
            application_id=app1.id,
            from_status=None,
            to_status="applied",
            actor_user_id=stu_u1.id,
            reason="Student submitted application",
            created_at=now - timedelta(days=2),
        ),
        ApplicationTransition(
            application_id=app1.id,
            from_status="applied",
            to_status="screening",
            actor_user_id=recruiter_1.id,
            reason="Shortlisted after initial profile review",
            created_at=now - timedelta(days=1),
        ),
        ApplicationNote(
            application_id=app1.id,
            author_user_id=recruiter_1.id,
            visibility="review_team",
            body="Strong FastAPI + SQL project background; invite for technical round.",
        ),
    ])

    create_notification(
        db,
        institution_id=inst.id,
        recipient_user_id=stu_u1.id,
        event_type="application_status_changed",
        title="Application update: Northstar Labs",
        body="Your application for Graduate Software Engineer moved from applied to screening.",
        resource_type="application",
        resource_id=app1.id,
        dedupe_key=f"seed_app_trn:{app1.id}:2",
    )
    db.commit()
