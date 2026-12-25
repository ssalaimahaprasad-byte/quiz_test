"""Comprehensive automated verification suite for Smart AI-Powered Online Quiz Application."""
import io
import os
import re
import sys
import tempfile
from datetime import timedelta
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend"))

# Isolate test database before importing app
_tmp_db = tempfile.NamedTemporaryFile(suffix=".db", delete=False)
_tmp_db.close()
os.environ["DATABASE_URL"] = f"sqlite:///{Path(_tmp_db.name).as_posix()}"
os.environ["DEFAULT_ADMIN_USERNAME"] = "admin"
os.environ["DEFAULT_ADMIN_PASSWORD"] = "AdminPass@123"
os.environ["AI_ALLOW_DEMO_FALLBACK"] = "true"
os.environ["GEMINI_API_KEY"] = ""
os.environ["OPENAI_API_KEY"] = ""
os.environ["LOGIN_RATE_LIMIT_MAX_ATTEMPTS"] = "5"
os.environ["LOGIN_RATE_LIMIT_WINDOW_SECONDS"] = "60"

from app.database import SessionLocal  # noqa: E402
from app.main import app  # noqa: E402
from app.models import QuizAttempt  # noqa: E402
from app.models.entities import utcnow  # noqa: E402


@pytest.fixture(scope="module")
def client():
    with TestClient(app) as c:
        yield c
    try:
        os.unlink(_tmp_db.name)
    except OSError:
        pass


def admin_login(client):
    r = client.post("/api/auth/admin/login", json={"username": "admin", "password": "AdminPass@123"})
    assert r.status_code == 200, r.text
    return r.json()["access_token"]


def student_login(client, sid, pw):
    r = client.post("/api/auth/student/login", json={"student_id": sid, "password": pw})
    assert r.status_code == 200, r.text
    return r.json()["access_token"]


def test_health_and_frontend_pages(client):
    r = client.get("/api/health")
    assert r.status_code == 200
    assert r.json()["status"] == "ok"

    for page in ("/", "/index.html", "/login.html", "/admin-dashboard.html", "/student-dashboard.html", "/quiz.html", "/results.html"):
        pr = client.get(page)
        assert pr.status_code == 200, f"Failed to serve {page}"

    # Verify separate login pages are removed
    assert client.get("/admin-login.html").status_code == 404
    assert client.get("/student-login.html").status_code == 404

    # Verify single login page has NO separate role buttons and NO self-registration
    login_visible = re.sub(r"<!--.*?-->", "", client.get("/login.html").text, flags=re.S).lower()
    assert "user id / username" in login_visible
    assert "remember me" in login_visible
    assert "forgot password?" in login_visible
    assert "admin login" not in login_visible
    assert "student login" not in login_visible
    assert "sign up" not in login_visible
    assert "secure access:" not in login_visible

    # Verify no student register endpoint exists
    reg = client.post("/api/auth/student/register", json={"student_id": "X", "password": "Y"})
    assert reg.status_code in (404, 405)


def test_unified_login_role_based_detection(client):
    # 1. Admin credentials -> role='admin'
    a_res = client.post(
        "/api/auth/login",
        json={"identifier": "admin", "password": "AdminPass@123", "remember_me": True},
    )
    assert a_res.status_code == 200, a_res.text
    assert a_res.json()["role"] == "admin"
    assert "password" not in a_res.json()["user"]
    assert "password_hash" not in a_res.json()["user"]
    ah = {"Authorization": f"Bearer {a_res.json()['access_token']}"}

    # Create a student for unified login check
    st = client.post(
        "/api/admin/students",
        headers=ah,
        json={"full_name": "Unified Student", "register_number": "REG-UNI-1", "department": "CSE", "year": "2026", "section": "A", "student_id": "STU-UNI-01", "password": "UniPass@123"},
    )
    assert st.status_code == 201, st.text

    # 2. Student credentials -> role='student' (even if client tries sneaking a role field)
    s_res = client.post(
        "/api/auth/login",
        json={"identifier": "STU-UNI-01", "password": "UniPass@123", "remember_me": False, "role": "admin"},
    )
    assert s_res.status_code == 200, s_res.text
    assert s_res.json()["role"] == "student"
    assert "password" not in s_res.json()["user"]
    assert "password_hash" not in s_res.json()["user"]
    sh = {"Authorization": f"Bearer {s_res.json()['access_token']}"}

    # 3. Invalid credentials -> 401 proper error message
    bad = client.post(
        "/api/auth/login",
        json={"identifier": "STU-UNI-01", "password": "WrongPassword!"},
    )
    assert bad.status_code == 401
    assert "Invalid User ID / Username or password" in bad.json()["detail"]

    # 4. Student attempting to access Admin routes -> 403 Access denied
    assert client.get("/api/admin/dashboard", headers=sh).status_code == 403
    assert client.get("/api/admin/students", headers=sh).status_code == 403
    assert client.get("/api/auth/admin/me", headers=sh).status_code == 403

    # 5. Logout succeeds with valid token
    out = client.post("/api/auth/logout", headers=sh)
    assert out.status_code == 200

    # Clean up test student so subsequent tests start cleanly
    client.delete(f"/api/admin/students/{st.json()['student']['id']}", headers=ah)


def test_admin_student_management_and_rbac(client):
    admin_tok = admin_login(client)
    ah = {"Authorization": f"Bearer {admin_tok}"}

    # Create student A with auto-generated credentials
    r1 = client.post(
        "/api/admin/students",
        headers=ah,
        json={"full_name": "Alice Tester", "register_number": "REG-A1", "department": "CSE", "year": "2026", "section": "A"},
    )
    assert r1.status_code == 201, r1.text
    a_sid = r1.json()["credentials"]["student_id"]
    a_pw = r1.json()["credentials"]["initial_password"]
    a_id = r1.json()["student"]["id"]

    # Duplicate register number rejected
    dup = client.post(
        "/api/admin/students",
        headers=ah,
        json={"full_name": "Dup", "register_number": "REG-A1", "department": "CSE", "year": "2026", "section": "A"},
    )
    assert dup.status_code == 409

    # Create student B via CSV import
    csv_data = "full_name,register_number,department,year,section,student_id,password\nBob Tester,REG-B1,CSE,2026,A,STU-BOB-01,BobPass@123\n"
    imp = client.post(
        "/api/admin/students/import",
        headers=ah,
        files={"file": ("students.csv", io.BytesIO(csv_data.encode("utf-8")), "text/csv")},
    )
    assert imp.status_code == 200
    assert imp.json()["imported_count"] == 1

    # Student login works for Alice and Bob
    a_tok = student_login(client, a_sid, a_pw)
    sh_a = {"Authorization": f"Bearer {a_tok}"}

    # RBAC: student CANNOT access admin endpoints
    assert client.get("/api/admin/students", headers=sh_a).status_code == 403
    assert client.get("/api/admin/dashboard", headers=sh_a).status_code == 403

    # Export students Excel
    exp = client.get("/api/admin/students/export", headers=ah)
    assert exp.status_code == 200
    assert exp.headers["content-type"].startswith("application/vnd.openxmlformats")

    # Deactivate Alice -> blocked from login
    tog = client.patch(f"/api/admin/students/{a_id}/toggle-active", headers=ah)
    assert tog.status_code == 200 and tog.json()["is_active"] is False
    bad_login = client.post("/api/auth/student/login", json={"student_id": a_sid, "password": a_pw})
    assert bad_login.status_code == 403
    # Reactivate Alice
    client.patch(f"/api/admin/students/{a_id}/toggle-active", headers=ah)


def test_ai_generator_distribution_and_mandatory_approval(client):
    admin_tok = admin_login(client)
    ah = {"Authorization": f"Bearer {admin_tok}"}

    # Generate 10 Mixed questions -> must produce 4 Easy, 3 Medium, 3 Hard
    gen = client.post(
        "/api/admin/ai/generate",
        headers=ah,
        json={
            "subject_name": "Cloud Computing",
            "unit_name": "Cloud Architecture",
            "topic": "Virtualization",
            "num_questions": 10,
            "difficulty": "Mixed",
            "language": "English",
        },
    )
    assert gen.status_code == 200, gen.text
    payload = gen.json()
    assert payload["generated_count"] == 10
    assert payload["requested_distribution"] == {"Easy": 4, "Medium": 3, "Hard": 3}
    drafts = payload["drafts"]
    assert sum(1 for d in drafts if d["difficulty"] == "Easy") == 4
    assert sum(1 for d in drafts if d["difficulty"] == "Medium") == 3
    assert sum(1 for d in drafts if d["difficulty"] == "Hard") == 3

    # Mandatory approval gate: pending AI drafts MUST NOT appear in Question Bank yet!
    qb_before = client.get("/api/admin/questions", headers=ah).json()
    assert qb_before["total"] == 0

    # Edit one draft & regenerate one draft
    edit = client.put(
        f"/api/admin/ai/drafts/{drafts[0]['id']}",
        headers=ah,
        json={"question_text": "Edited AI virtualization question for verification?", "difficulty": "Easy"},
    )
    assert edit.status_code == 200
    assert "Edited AI virtualization" in edit.json()["question_text"]

    regen = client.post(f"/api/admin/ai/drafts/{drafts[1]['id']}/regenerate", headers=ah)
    assert regen.status_code == 200

    # Approve 8 drafts; delete 2 drafts
    approve_ids = [d["id"] for d in drafts[:8]]
    app_res = client.post("/api/admin/ai/approve", headers=ah, json={"draft_ids": approve_ids})
    assert app_res.status_code == 200
    assert app_res.json()["approved_count"] == 8

    for d in drafts[8:]:
        del_r = client.delete(f"/api/admin/ai/drafts/{d['id']}", headers=ah)
        assert del_r.status_code == 200

    qb_after = client.get("/api/admin/questions", headers=ah).json()
    assert qb_after["total"] == 8

    # Custom distribution mismatch rejected
    bad = client.post(
        "/api/admin/ai/generate",
        headers=ah,
        json={
            "subject_name": "Cloud",
            "unit_name": "U1",
            "topic": "T1",
            "num_questions": 5,
            "easy_count": 2,
            "medium_count": 2,
            "hard_count": 2,
        },
    )
    assert bad.status_code == 422


def test_quiz_randomization_timer_autosave_evaluation_and_isolation(client):
    admin_tok = admin_login(client)
    ah = {"Authorization": f"Bearer {admin_tok}"}

    # Get approved questions & subject
    subjects = client.get("/api/admin/subjects", headers=ah).json()
    subj_id = subjects[0]["id"]
    qs = client.get("/api/admin/questions", headers=ah).json()["items"]
    q_ids = [q["id"] for q in qs]
    assert len(q_ids) >= 8

    # Create published quiz picking 5 from pool of 8
    quiz_res = client.post(
        "/api/admin/quizzes",
        headers=ah,
        json={
            "title": "Virtualization Test Quiz",
            "subject_id": subj_id,
            "question_ids": q_ids,
            "total_questions": 5,
            "duration_minutes": 10,
            "max_marks": 10,
            "negative_marks": 0.5,
            "pass_percentage": 40,
            "is_published": True,
            "randomize_questions": True,
            "randomize_options": True,
            "allow_review": True,
            "allow_retakes": False,
        },
    )
    assert quiz_res.status_code == 201, quiz_res.text
    quiz_id = quiz_res.json()["id"]

    # Login Bob
    bob_tok = student_login(client, "STU-BOB-01", "BobPass@123")
    bh = {"Authorization": f"Bearer {bob_tok}"}

    # Start quiz
    start1 = client.post(f"/api/student/quizzes/{quiz_id}/start", headers=bh)
    assert start1.status_code == 200, start1.text
    attempt_data = start1.json()
    attempt_id = attempt_data["attempt_id"]
    order1 = [q["question_id"] for q in attempt_data["questions"]]
    assert len(order1) == 5
    # Correct answers MUST NOT be leaked during active attempt
    assert all("is_correct" not in o for q in attempt_data["questions"] for o in q["options"])
    assert all("explanation" not in q for q in attempt_data["questions"])

    # Refresh / re-start returns exact SAME question order & does not reset timer
    start2 = client.post(f"/api/student/quizzes/{quiz_id}/start", headers=bh)
    assert start2.status_code == 200
    assert start2.json()["attempt_id"] == attempt_id
    assert [q["question_id"] for q in start2.json()["questions"]] == order1

    # Save answer for first 2 questions
    q0 = attempt_data["questions"][0]
    save_r = client.post(
        f"/api/student/attempts/{attempt_id}/answer",
        headers=bh,
        json={"question_id": q0["question_id"], "selected_option_id": q0["options"][0]["id"]},
    )
    assert save_r.status_code == 200 and save_r.json()["saved"] is True

    # Submit quiz twice -> idempotent, produces exact same result_id
    sub1 = client.post(f"/api/student/attempts/{attempt_id}/submit", headers=bh)
    sub2 = client.post(f"/api/student/attempts/{attempt_id}/submit", headers=bh)
    assert sub1.status_code == 200 and sub2.status_code == 200
    assert sub1.json()["result_id"] == sub2.json()["result_id"]
    bob_result_id = sub1.json()["result_id"]

    # Retake disabled -> starting again rejected
    assert client.post(f"/api/student/quizzes/{quiz_id}/start", headers=bh).status_code == 409

    # Bob can view his result + review + download PDF
    res_get = client.get(f"/api/student/results/{bob_result_id}", headers=bh)
    assert res_get.status_code == 200
    assert len(res_get.json()["review"]) == 5
    pdf = client.get(f"/api/student/results/{bob_result_id}/pdf", headers=bh)
    assert pdf.status_code == 200 and pdf.content.startswith(b"%PDF")

    # Create Charlie and verify strict ownership isolation (Charlie cannot see Bob's result!)
    c_res = client.post(
        "/api/admin/students",
        headers=ah,
        json={"full_name": "Charlie", "register_number": "REG-C1", "department": "CSE", "year": "2026", "section": "A", "student_id": "STU-CHARLIE", "password": "Charlie@123"},
    )
    assert c_res.status_code == 201
    ch_tok = student_login(client, "STU-CHARLIE", "Charlie@123")
    ch = {"Authorization": f"Bearer {ch_tok}"}
    assert client.get(f"/api/student/results/{bob_result_id}", headers=ch).status_code == 404
    assert client.get(f"/api/student/results/{bob_result_id}/pdf", headers=ch).status_code == 404

    # Verify individual timer expiry auto-submits cleanly
    c_start = client.post(f"/api/student/quizzes/{quiz_id}/start", headers=ch)
    assert c_start.status_code == 200
    c_attempt_id = c_start.json()["attempt_id"]
    db = SessionLocal()
    try:
        att = db.get(QuizAttempt, c_attempt_id)
        assert att is not None
        att.expires_at = utcnow() - timedelta(seconds=5)
        db.commit()
    finally:
        db.close()

    expired_check = client.get(f"/api/student/attempts/{c_attempt_id}", headers=ch)
    assert expired_check.status_code == 200
    assert expired_check.json()["already_submitted"] is True
    assert expired_check.json()["auto_submitted"] is True

    # Admin analytics, Excel export, PDF export, dashboard, and live monitoring
    assert client.get("/api/admin/dashboard", headers=ah).status_code == 200
    assert client.get("/api/admin/monitoring/live", headers=ah).status_code == 200
    analytics = client.get("/api/admin/results", headers=ah)
    assert analytics.status_code == 200
    assert analytics.json()["stats"]["total_attempts"] == 2
    assert client.get("/api/admin/reports/results/excel", headers=ah).status_code == 200
    assert client.get("/api/admin/reports/results/pdf", headers=ah).content.startswith(b"%PDF")


def test_login_rate_limiting(client):
    for _ in range(5):
        r = client.post("/api/auth/student/login", json={"student_id": "NOPE", "password": "wrong"})
        assert r.status_code == 401
    blocked = client.post("/api/auth/student/login", json={"student_id": "NOPE", "password": "wrong"})
    assert blocked.status_code == 429
