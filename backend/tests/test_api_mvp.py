from datetime import datetime, timedelta, timezone
import os
from app.core.config import get_settings
from app.core.security import hash_password
from app.models.models import Institution, User


def _login(client, email: str, password: str = "RankWise#2026") -> dict:
    resp = client.post("/api/v1/auth/login", json={"email": email, "password": password})
    assert resp.status_code == 200, resp.text
    return resp.json()


def _auth_header(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def test_health_and_unauthenticated_rejection(client):
    assert client.get("/healthz").status_code == 200
    assert client.get("/readyz").status_code == 200

    res = client.get("/api/v1/me")
    assert res.status_code == 401
    assert res.headers["content-type"].startswith("application/problem+json")
    body = res.json()
    assert body["code"] == "authentication_required"
    assert "requestId" in body


def test_csv_import_reports_errors_without_silent_drops(client):
    officer = _login(client, "placement@northbridge.edu")
    csv_data = (
        "roll_number,email,display_name,department,graduation_year,cgpa,cgpa_scale,backlog_count\n"
        "NB2027CS099,meera@northbridge.edu,Meera Iyer,Computer Science,2027,8.9,10.0,0\n"
        "NB2027CS100,badcgpa@northbridge.edu,Bad Cgpa,Computer Science,2027,12.5,10.0,0\n"
        ",missing@northbridge.edu,Missing Roll,Computer Science,2027,8.0,10.0,0\n"
    )
    resp = client.post(
        "/api/v1/students/imports",
        headers=_auth_header(officer["accessToken"]),
        files={"file": ("roster.csv", csv_data.encode("utf-8"), "text/csv")},
    )
    assert resp.status_code == 201, resp.text
    job = resp.json()
    assert job["totalRows"] == 3
    assert job["createdCount"] == 1
    assert job["failedCount"] == 2
    assert len(job["errors"]) == 2

    fetched = client.get(
        f"/api/v1/students/imports/{job['id']}",
        headers=_auth_header(officer["accessToken"]),
    )
    assert fetched.status_code == 200
    assert fetched.json()["createdCount"] == 1


def test_student_profile_permissions_and_academic_protection(client):
    aarav = _login(client, "aarav@northbridge.edu")
    headers = _auth_header(aarav["accessToken"])

    # Cannot update authoritative academic fields
    bad_patch = client.patch(
        "/api/v1/students/stu_aarav",
        headers=headers,
        json={"cgpa": 9.9},
    )
    assert bad_patch.status_code == 403

    # Cannot view another student
    other_get = client.get("/api/v1/students/stu_diya", headers=headers)
    assert other_get.status_code == 403

    # Can update editable skills
    ok_patch = client.patch(
        "/api/v1/students/stu_aarav",
        headers=headers,
        json={"skills": ["Python", "SQL", "FastAPI", "Docker"]},
    )
    assert ok_patch.status_code == 200
    assert "Docker" in ok_patch.json()["skills"]


def test_opportunity_etag_preview_publish_and_notifications(client):
    officer = _login(client, "placement@northbridge.edu")
    headers = _auth_header(officer["accessToken"])

    deadline = (datetime.now(timezone.utc) + timedelta(days=10)).isoformat()
    create_resp = client.post(
        "/api/v1/opportunities",
        headers=headers,
        json={
            "companyName": "Vertex AI Systems",
            "title": "Platform Engineer",
            "description": "Build distributed job orchestration.",
            "locations": ["Pune"],
            "applicationDeadline": deadline,
            "criteria": {
                "minimumCgpa": {"value": 8.0, "scale": 10.0},
                "allowedBranches": ["Computer Science"],
                "graduationYears": [2027],
                "maximumBacklogs": 0,
                "requiredSkills": ["Python"],
            },
        },
    )
    assert create_resp.status_code == 201, create_resp.text
    opp = create_resp.json()
    etag = create_resp.headers["ETag"]

    # Stale If-Match rejected with 409
    stale = client.patch(
        f"/api/v1/opportunities/{opp['id']}",
        headers={**headers, "If-Match": '"99"'},
        json={"title": "Updated"},
    )
    assert stale.status_code == 409

    # Valid If-Match updates criteria version
    patched = client.patch(
        f"/api/v1/opportunities/{opp['id']}",
        headers={**headers, "If-Match": etag},
        json={"criteria": {"minimumCgpa": {"value": 7.8, "scale": 10.0}, "allowedBranches": ["Computer Science"], "graduationYears": [2027], "maximumBacklogs": 0, "requiredSkills": ["Python"]}},
    )
    assert patched.status_code == 200
    assert patched.json()["currentCriteriaVersion"] == 2

    # Preview eligibility
    preview = client.post(
        f"/api/v1/opportunities/{opp['id']}/eligibility-preview",
        headers=headers,
        json={"criteria": patched.json()["criteria"]},
    )
    assert preview.status_code == 200
    assert preview.json()["counts"]["eligible"] >= 1
    assert preview.json()["counts"]["needs_review"] >= 1

    # Publish & check student notification
    pub = client.post(f"/api/v1/opportunities/{opp['id']}/publish", headers=headers)
    assert pub.status_code == 200
    assert pub.json()["status"] == "published"

    aarav = _login(client, "aarav@northbridge.edu")
    notifs = client.get("/api/v1/notifications", headers=_auth_header(aarav["accessToken"]))
    assert notifs.status_code == 200
    assert any("Vertex AI Systems" in n["title"] for n in notifs.json()["items"])


def test_application_idempotency_duplicate_and_validation(client):
    aarav = _login(client, "aarav@northbridge.edu")
    aarav_h = _auth_header(aarav["accessToken"])

    # Aarav is eligible for Meridian Cloud (opp_meridian_cloud)
    submit_payload = {"acknowledgementVersion": "placement-terms-2026-01"}
    r1 = client.post(
        "/api/v1/opportunities/opp_meridian_cloud/applications",
        headers={**aarav_h, "Idempotency-Key": "idem-key-1"},
        json=submit_payload,
    )
    assert r1.status_code == 201, r1.text
    app_id = r1.json()["id"]

    # Exact idempotent replay returns same 201 ID
    r_replay = client.post(
        "/api/v1/opportunities/opp_meridian_cloud/applications",
        headers={**aarav_h, "Idempotency-Key": "idem-key-1"},
        json=submit_payload,
    )
    assert r_replay.status_code == 201
    assert r_replay.json()["id"] == app_id

    # New Idempotency-Key duplicate active application returns 409
    r_dup = client.post(
        "/api/v1/opportunities/opp_meridian_cloud/applications",
        headers={**aarav_h, "Idempotency-Key": "idem-key-2"},
        json=submit_payload,
    )
    assert r_dup.status_code == 409

    # Ineligible student (Diya -> opp_northstar_swe) gets 422
    diya = _login(client, "diya@northbridge.edu")
    r_inelig = client.post(
        "/api/v1/opportunities/opp_northstar_swe/applications",
        headers=_auth_header(diya["accessToken"]),
        json=submit_payload,
    )
    assert r_inelig.status_code == 422

    # Needs-review student (Kabir missing CGPA) gets 422 under default policy
    kabir = _login(client, "kabir@northbridge.edu")
    r_review = client.post(
        "/api/v1/opportunities/opp_northstar_swe/applications",
        headers=_auth_header(kabir["accessToken"]),
        json=submit_payload,
    )
    assert r_review.status_code == 422

    # Closed opportunity returns 410
    officer = _login(client, "placement@northbridge.edu")
    client.post("/api/v1/opportunities/opp_meridian_cloud/close", headers=_auth_header(officer["accessToken"]))
    r_closed = client.post(
        "/api/v1/opportunities/opp_meridian_cloud/applications",
        headers=_auth_header(diya["accessToken"]),
        json=submit_payload,
    )
    assert r_closed.status_code == 410


def test_recruiter_isolation_stage_transitions_and_private_notes(client):
    rec1 = _login(client, "recruiter@northstar.io")
    rec1_h = _auth_header(rec1["accessToken"])

    # Recruiter 1 can list & view opp_northstar_swe applications
    apps_resp = client.get("/api/v1/applications", headers=rec1_h)
    assert apps_resp.status_code == 200
    assert all(a["opportunityId"] == "opp_northstar_swe" for a in apps_resp.json()["items"])

    # Recruiter 1 CANNOT access opp_meridian_cloud or its analytics
    assert client.get("/api/v1/opportunities/opp_meridian_cloud", headers=rec1_h).status_code == 403
    assert client.get("/api/v1/analytics/opportunities/opp_meridian_cloud", headers=rec1_h).status_code == 403
    assert client.get("/api/v1/applications?opportunityId=opp_meridian_cloud", headers=rec1_h).status_code == 403

    # Stale expectedVersion returns 409
    stale_trn = client.post(
        "/api/v1/applications/app_demo_1/transitions",
        headers=rec1_h,
        json={"toStatus": "interview", "reason": "Tech round", "expectedVersion": 1},
    )
    assert stale_trn.status_code == 409

    # Valid transition updates status & creates student notification
    ok_trn = client.post(
        "/api/v1/applications/app_demo_1/transitions",
        headers=rec1_h,
        json={"toStatus": "interview", "reason": "Tech round", "expectedVersion": 2},
    )
    assert ok_trn.status_code == 200
    assert ok_trn.json()["status"] == "interview"
    assert len(ok_trn.json()["notes"]) >= 1  # Reviewer sees notes

    # Student sees timeline, NEVER sees private review_team notes
    aarav = _login(client, "aarav@northbridge.edu")
    stu_app = client.get("/api/v1/applications/app_demo_1", headers=_auth_header(aarav["accessToken"]))
    assert stu_app.status_code == 200
    assert "notes" not in stu_app.json()
    assert [t["toStatus"] for t in stu_app.json()["timeline"]] == ["applied", "screening", "interview"]


def test_cross_institution_isolation(client, db_session_factory):
    TestingSessionLocal, _ = db_session_factory
    db = TestingSessionLocal()
    try:
        other_inst = Institution(id="inst_other", name="Other University", cgpa_scale=10.0)
        db.add(other_inst)
        db.flush()
        other_officer = User(
            id="usr_other_officer",
            institution_id="inst_other",
            email="officer@other.edu",
            display_name="Other Officer",
            role="placement_officer",
            status="active",
            password_hash=hash_password("RankWise#2026"),
        )
        db.add(other_officer)
        db.commit()
    finally:
        db.close()

    other = _login(client, "officer@other.edu")
    other_h = _auth_header(other["accessToken"])
    assert client.get("/api/v1/students/stu_aarav", headers=other_h).status_code == 404
    assert client.get("/api/v1/opportunities/opp_northstar_swe", headers=other_h).status_code == 404
    assert client.get("/api/v1/applications/app_demo_1", headers=other_h).status_code == 404


def test_analytics_exports_and_ai_toggle(client):
    officer = _login(client, "placement@northbridge.edu")
    headers = _auth_header(officer["accessToken"])

    # Placement analytics separates offers vs confirmed placements
    rep = client.get("/api/v1/analytics/placements", headers=headers)
    assert rep.status_code == 200
    data = rep.json()
    assert "asOf" in data
    assert "metricDefinitionVersion" in data
    assert data["counts"]["confirmedPlacements"] == 0

    # Export creates audited CSV & signed download link works
    exp = client.post(
        "/api/v1/exports",
        headers=headers,
        json={"exportType": "applications_roster"},
    )
    assert exp.status_code == 201
    dl_url = exp.json()["downloadUrl"]
    dl = client.get(dl_url)
    assert dl.status_code == 200
    assert "NB2027CS001" in dl.text

    # Audit log contains export.created
    audits = client.get("/api/v1/audit-events?action=export.created", headers=headers)
    assert audits.status_code == 200
    assert len(audits.json()["items"]) >= 1

    # AI disabled returns 503 cleanly
    ai_off = client.post(
        "/api/v1/opportunities/opp_northstar_swe/match-summary",
        headers=headers,
        json={"studentId": "stu_aarav"},
    )
    assert ai_off.status_code == 503

    # Enable AI and verify advisory resume upload + parsing + match summary
    os.environ["AI_ENABLED"] = "true"
    get_settings.cache_clear()
    try:
        aarav = _login(client, "aarav@northbridge.edu")
        aarav_h = _auth_header(aarav["accessToken"])
        up = client.post(
            "/api/v1/students/stu_aarav/resume-upload",
            headers=aarav_h,
            files={"file": ("aarav_cv.txt", b"Built Kubernetes and AWS microservices with Python.", "text/plain")},
        )
        assert up.status_code == 201
        res_id = up.json()["resumeId"]

        comp = client.post(
            "/api/v1/students/stu_aarav/resume-upload/complete",
            headers=aarav_h,
            json={"resumeId": res_id, "initiateParsing": True},
        )
        assert comp.status_code == 200
        job_id = comp.json()["analysisJobId"]
        assert job_id is not None

        parsed = client.get(f"/api/v1/resume-analysis/{job_id}", headers=aarav_h)
        assert parsed.status_code == 200
        assert parsed.json()["generated"] is True
        suggested_skills = [s["value"] for s in parsed.json()["suggestions"] if s["field"] == "skills"]
        assert "Kubernetes" in suggested_skills

        match = client.post(
            "/api/v1/opportunities/opp_northstar_swe/match-summary",
            headers=headers,
            json={"studentId": "stu_aarav"},
        )
        assert match.status_code == 200
        assert match.json()["generated"] is True
        assert len(match.json()["supportingEvidence"]) >= 1
    finally:
        os.environ["AI_ENABLED"] = "false"
        get_settings.cache_clear()
