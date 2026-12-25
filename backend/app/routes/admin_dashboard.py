"""Admin Dashboard summary KPIs and Live Quiz Monitoring endpoints."""
from datetime import timedelta

from fastapi import APIRouter, Depends, Query
from sqlalchemy import func
from sqlalchemy.orm import Session, joinedload

from app.auth.dependencies import require_admin
from app.database import get_db
from app.models import (
    ActivityLog,
    Admin,
    Question,
    Quiz,
    QuizAttempt,
    QuizResult,
    Student,
    StudentAnswer,
)
from app.models.entities import utcnow
from app.services.quiz_service import get_quiz_availability_status

router = APIRouter(prefix="/api/admin", tags=["Admin Dashboard & Monitoring"])


@router.get("/dashboard")
def get_dashboard_summary(
    db: Session = Depends(get_db),
    admin: Admin = Depends(require_admin),
):
    now = utcnow()
    total_students = db.query(func.count(Student.id)).scalar() or 0
    active_students = db.query(func.count(Student.id)).filter(Student.is_active.is_(True)).scalar() or 0
    total_quizzes = db.query(func.count(Quiz.id)).scalar() or 0
    total_questions = (
        db.query(func.count(Question.id))
        .filter(Question.is_approved.is_(True), Question.is_active.is_(True))
        .scalar()
        or 0
    )

    scheduled_quizzes = (
        db.query(func.count(Quiz.id))
        .filter(
            Quiz.is_published.is_(True),
            Quiz.is_active.is_(True),
            Quiz.available_from.isnot(None),
            Quiz.available_from > now,
        )
        .scalar()
        or 0
    )
    active_quizzes = (
        db.query(func.count(Quiz.id))
        .filter(
            Quiz.is_published.is_(True),
            Quiz.is_active.is_(True),
        )
        .scalar()
        or 0
    )

    completed_attempts = db.query(func.count(QuizResult.id)).scalar() or 0
    live_attempts = (
        db.query(func.count(QuizAttempt.id))
        .filter(QuizAttempt.status == "in_progress", QuizAttempt.expires_at > now)
        .scalar()
        or 0
    )

    avg_score_raw = db.query(func.avg(QuizResult.percentage)).scalar()
    highest_score_raw = db.query(func.max(QuizResult.percentage)).scalar()
    avg_score = round(float(avg_score_raw), 2) if avg_score_raw is not None else 0.0
    highest_score = round(float(highest_score_raw), 2) if highest_score_raw is not None else 0.0

    recent_logs = (
        db.query(ActivityLog)
        .order_by(ActivityLog.created_at.desc())
        .limit(12)
        .all()
    )
    recent_results = (
        db.query(QuizResult)
        .options(joinedload(QuizResult.student), joinedload(QuizResult.quiz))
        .order_by(QuizResult.completed_at.desc())
        .limit(8)
        .all()
    )

    # Difficulty breakdown of approved Question Bank
    diff_rows = (
        db.query(Question.difficulty, func.count(Question.id))
        .filter(Question.is_approved.is_(True), Question.is_active.is_(True))
        .group_by(Question.difficulty)
        .all()
    )
    difficulty_counts = {"Easy": 0, "Medium": 0, "Hard": 0}
    for d, c in diff_rows:
        difficulty_counts[d] = c

    return {
        "metrics": {
            "total_students": total_students,
            "active_students": active_students,
            "total_quizzes": total_quizzes,
            "active_quizzes": active_quizzes,
            "scheduled_quizzes": scheduled_quizzes,
            "total_questions": total_questions,
            "completed_attempts": completed_attempts,
            "live_attempts": live_attempts,
            "average_score": avg_score,
            "highest_score": highest_score,
        },
        "difficulty_counts": difficulty_counts,
        "recent_activity": [
            {
                "id": l.id,
                "actor_role": l.actor_role,
                "actor_label": l.actor_label,
                "action": l.action,
                "details": l.details,
                "created_at": l.created_at.isoformat() + "Z",
            }
            for l in recent_logs
        ],
        "recent_results": [
            {
                "id": r.id,
                "student_id": r.student.student_id if r.student else "",
                "student_name": r.student.full_name if r.student else "",
                "quiz_title": r.quiz.title if r.quiz else "",
                "obtained_marks": r.obtained_marks,
                "total_marks": r.total_marks,
                "percentage": r.percentage,
                "passed": r.passed,
                "completed_at": r.completed_at.isoformat() + "Z",
            }
            for r in recent_results
        ],
    }


@router.get("/monitoring/live")
def get_live_monitoring(
    quiz_id: int | None = Query(default=None),
    db: Session = Depends(get_db),
    admin: Admin = Depends(require_admin),
):
    now = utcnow()
    quizzes_q = db.query(Quiz).filter(Quiz.is_published.is_(True))
    if quiz_id:
        quizzes_q = quizzes_q.filter(Quiz.id == quiz_id)
    quizzes = quizzes_q.order_by(Quiz.created_at.desc()).all()

    attempts_q = (
        db.query(QuizAttempt)
        .options(joinedload(QuizAttempt.student), joinedload(QuizAttempt.quiz))
    )
    if quiz_id:
        attempts_q = attempts_q.filter(QuizAttempt.quiz_id == quiz_id)
    recent_cutoff = now - timedelta(hours=24)
    attempts = (
        attempts_q.filter(
            (QuizAttempt.status == "in_progress") | (QuizAttempt.started_at >= recent_cutoff)
        )
        .order_by(QuizAttempt.started_at.desc())
        .limit(300)
        .all()
    )

    attempt_ids = [a.id for a in attempts]
    answered_counts = {}
    if attempt_ids:
        rows = (
            db.query(StudentAnswer.attempt_id, func.count(StudentAnswer.id))
            .filter(
                StudentAnswer.attempt_id.in_(attempt_ids),
                StudentAnswer.selected_option_id.isnot(None),
            )
            .group_by(StudentAnswer.attempt_id)
            .all()
        )
        answered_counts = {aid: cnt for aid, cnt in rows}

    active_list = []
    submitted_count = 0
    in_progress_count = 0
    expired_pending_count = 0

    for a in attempts:
        remaining = max(0, int((a.expires_at - now).total_seconds()))
        if a.status == "in_progress":
            if remaining == 0:
                expired_pending_count += 1
            else:
                in_progress_count += 1
        else:
            submitted_count += 1
        active_list.append(
            {
                "attempt_id": a.id,
                "quiz_id": a.quiz_id,
                "quiz_title": a.quiz.title if a.quiz else "",
                "student_code": a.student.student_id if a.student else "",
                "student_name": a.student.full_name if a.student else "",
                "department": a.student.department if a.student else "",
                "year": a.student.year if a.student else "",
                "section": a.student.section if a.student else "",
                "status": a.status,
                "answered_count": answered_counts.get(a.id, 0),
                "total_questions": a.quiz.total_questions if a.quiz else 0,
                "started_at": a.started_at.isoformat() + "Z",
                "expires_at": a.expires_at.isoformat() + "Z",
                "remaining_seconds": remaining if a.status == "in_progress" else 0,
                "last_saved_at": a.last_saved_at.isoformat() + "Z" if a.last_saved_at else None,
            }
        )

    return {
        "server_time": now.isoformat() + "Z",
        "summary": {
            "in_progress": in_progress_count,
            "submitted_24h": submitted_count,
            "expired_pending": expired_pending_count,
        },
        "quizzes": [
            {
                "id": q.id,
                "title": q.title,
                "status": get_quiz_availability_status(q),
                "duration_minutes": q.duration_minutes,
            }
            for q in quizzes
        ],
        "attempts": active_list,
    }
