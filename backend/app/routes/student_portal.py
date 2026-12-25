"""Student Portal endpoints: Dashboard, Start/Resume Quiz, Individual Timer, Auto-save, Submit."""
import json

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy import func
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, joinedload, selectinload

from app.auth.dependencies import get_client_ip, require_student
from app.database import get_db
from app.models import (
    AnswerOption,
    Quiz,
    QuizAttempt,
    QuizResult,
    Student,
    StudentAnswer,
)
from app.models.entities import utcnow
from app.schemas import BulkSaveAnswersRequest, SaveAnswerRequest
from app.services.activity_service import log_activity
from app.services.evaluation_service import finalize_and_evaluate_attempt
from app.services.quiz_service import (
    create_randomized_attempt,
    get_quiz_availability_status,
    is_student_eligible_for_quiz,
    serialize_attempt_payload,
)

router = APIRouter(prefix="/api/student", tags=["Student Portal & Quiz Engine"])


@router.get("/dashboard")
def student_dashboard(
    db: Session = Depends(get_db),
    student: Student = Depends(require_student),
):
    now = utcnow()
    quizzes = (
        db.query(Quiz)
        .options(joinedload(Quiz.subject))
        .filter(Quiz.is_published.is_(True), Quiz.is_active.is_(True))
        .order_by(Quiz.created_at.desc())
        .all()
    )

    my_attempts = (
        db.query(QuizAttempt)
        .options(joinedload(QuizAttempt.result))
        .filter(QuizAttempt.student_id == student.id)
        .order_by(QuizAttempt.created_at.desc())
        .all()
    )
    attempts_by_quiz = {}
    for a in my_attempts:
        attempts_by_quiz.setdefault(a.quiz_id, []).append(a)

    available = []
    upcoming = []
    completed = []

    for q in quizzes:
        if not is_student_eligible_for_quiz(db, q, student):
            continue

        q_attempts = attempts_by_quiz.get(q.id, [])
        active_attempt = next((a for a in q_attempts if a.status == "in_progress"), None)
        latest_submitted = next((a for a in q_attempts if a.status in ("submitted", "auto_submitted")), None)

        # Auto-finalize any expired in-progress attempt transparently
        if active_attempt and now >= active_attempt.expires_at:
            finalize_and_evaluate_attempt(db, active_attempt.id, auto_submitted=True)
            db.refresh(active_attempt)
            latest_submitted = active_attempt
            active_attempt = None

        status_flag = get_quiz_availability_status(q)
        base_info = {
            "id": q.id,
            "title": q.title,
            "description": q.description or "",
            "instructions": q.instructions or "",
            "subject_name": q.subject.name if q.subject else "",
            "total_questions": q.total_questions,
            "duration_minutes": q.duration_minutes,
            "max_marks": q.max_marks,
            "negative_marks": q.negative_marks,
            "pass_percentage": q.pass_percentage,
            "available_from": q.available_from.isoformat() + "Z" if q.available_from else None,
            "available_until": q.available_until.isoformat() + "Z" if q.available_until else None,
            "allow_review": q.allow_review,
            "allow_retakes": q.allow_retakes,
            "attempts_used": len(q_attempts),
            "active_attempt_id": active_attempt.id if active_attempt else None,
            "active_remaining_seconds": max(0, int((active_attempt.expires_at - now).total_seconds())) if active_attempt else None,
        }

        if latest_submitted and latest_submitted.result and not active_attempt:
            res = latest_submitted.result
            completed.append({
                **base_info,
                "result_id": res.id,
                "attempt_id": latest_submitted.id,
                "obtained_marks": res.obtained_marks,
                "total_marks": res.total_marks,
                "percentage": res.percentage,
                "passed": res.passed,
                "completed_at": res.completed_at.isoformat() + "Z",
                "can_retake": q.allow_retakes and status_flag == "available",
            })
            if q.allow_retakes and status_flag == "available":
                available.append({**base_info, "is_retake": True})
        elif active_attempt:
            available.append({**base_info, "is_resume": True})
        elif status_flag == "upcoming":
            upcoming.append(base_info)
        elif status_flag == "available":
            available.append({**base_info, "is_resume": False})

    # Recent results for quick history view
    my_results = (
        db.query(QuizResult)
        .options(joinedload(QuizResult.quiz))
        .filter(QuizResult.student_id == student.id)
        .order_by(QuizResult.completed_at.desc())
        .all()
    )

    return {
        "student": {
            "id": student.id,
            "student_id": student.student_id,
            "full_name": student.full_name,
            "register_number": student.register_number,
            "department": student.department,
            "year": student.year,
            "section": student.section,
        },
        "server_time": now.isoformat() + "Z",
        "available_quizzes": available,
        "upcoming_quizzes": upcoming,
        "completed_quizzes": completed,
        "results_history": [
            {
                "result_id": r.id,
                "attempt_id": r.attempt_id,
                "quiz_id": r.quiz_id,
                "quiz_title": r.quiz.title if r.quiz else "",
                "total_questions": r.total_questions,
                "correct_answers": r.correct_answers,
                "obtained_marks": r.obtained_marks,
                "total_marks": r.total_marks,
                "percentage": r.percentage,
                "passed": r.passed,
                "allow_review": r.quiz.allow_review if r.quiz else False,
                "completed_at": r.completed_at.isoformat() + "Z",
            }
            for r in my_results
        ],
    }


@router.post("/quizzes/{quiz_id}/start")
def start_or_resume_quiz(
    quiz_id: int,
    request: Request,
    db: Session = Depends(get_db),
    student: Student = Depends(require_student),
):
    quiz = db.get(Quiz, quiz_id)
    if not quiz or not quiz.is_published or not quiz.is_active:
        raise HTTPException(status_code=404, detail="Quiz not found or not currently available.")

    if not is_student_eligible_for_quiz(db, quiz, student):
        raise HTTPException(status_code=403, detail="You are not assigned to this quiz.")

    # Check if student already has an active in-progress attempt (resume WITHOUT reshuffling/resetting timer!)
    existing_active = (
        db.query(QuizAttempt)
        .options(selectinload(QuizAttempt.answers))
        .filter(
            QuizAttempt.quiz_id == quiz.id,
            QuizAttempt.student_id == student.id,
            QuizAttempt.status == "in_progress",
        )
        .order_by(QuizAttempt.attempt_number.desc())
        .first()
    )
    if existing_active:
        if utcnow() >= existing_active.expires_at:
            result = finalize_and_evaluate_attempt(
                db, existing_active.id, auto_submitted=True, ip_address=get_client_ip(request)
            )
            return {
                "already_submitted": True,
                "auto_submitted": True,
                "result_id": result.id,
                "attempt_id": existing_active.id,
                "message": "Your quiz timer expired and your attempt was automatically submitted.",
            }
        return serialize_attempt_payload(db, existing_active, quiz)

    # Check availability window for starting a NEW attempt
    avail = get_quiz_availability_status(quiz)
    if avail == "upcoming":
        raise HTTPException(status_code=400, detail="This quiz has not started yet.")
    if avail == "expired":
        raise HTTPException(status_code=400, detail="This quiz window has closed.")

    prev_attempts = (
        db.query(func.count(QuizAttempt.id))
        .filter(QuizAttempt.quiz_id == quiz.id, QuizAttempt.student_id == student.id)
        .scalar()
        or 0
    )
    if prev_attempts > 0 and not quiz.allow_retakes:
        last_result = (
            db.query(QuizResult)
            .filter(QuizResult.quiz_id == quiz.id, QuizResult.student_id == student.id)
            .order_by(QuizResult.completed_at.desc())
            .first()
        )
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"You have already completed this quiz (retakes are disabled).{f' Result ID: {last_result.id}' if last_result else ''}",
        )

    try:
        attempt = create_randomized_attempt(db, quiz, student, attempt_number=prev_attempts + 1)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except IntegrityError:
        db.rollback()
        # Race condition: student clicked Start Quiz twice simultaneously -> return the created attempt
        attempt = (
            db.query(QuizAttempt)
            .options(selectinload(QuizAttempt.answers))
            .filter(
                QuizAttempt.quiz_id == quiz.id,
                QuizAttempt.student_id == student.id,
                QuizAttempt.status == "in_progress",
            )
            .order_by(QuizAttempt.attempt_number.desc())
            .first()
        )
        if not attempt:
            raise HTTPException(status_code=409, detail="Attempt already exists. Please refresh.")

    log_activity(
        db,
        actor_role="student",
        actor_id=student.id,
        actor_label=student.student_id,
        action="quiz_started",
        entity_type="quiz",
        entity_id=quiz.id,
        details=f"Started attempt #{attempt.id} (expires {attempt.expires_at.isoformat()}Z)",
        ip_address=get_client_ip(request),
        commit=True,
    )
    attempt = (
        db.query(QuizAttempt)
        .options(selectinload(QuizAttempt.answers))
        .filter(QuizAttempt.id == attempt.id)
        .first()
    )
    return serialize_attempt_payload(db, attempt, quiz)


@router.get("/attempts/{attempt_id}")
def get_attempt_state(
    attempt_id: int,
    db: Session = Depends(get_db),
    student: Student = Depends(require_student),
):
    attempt = (
        db.query(QuizAttempt)
        .options(selectinload(QuizAttempt.answers))
        .filter(QuizAttempt.id == attempt_id, QuizAttempt.student_id == student.id)
        .first()
    )
    if not attempt:
        raise HTTPException(status_code=404, detail="Quiz attempt not found.")

    quiz = db.get(Quiz, attempt.quiz_id)
    if not quiz:
        raise HTTPException(status_code=404, detail="Quiz not found.")

    if attempt.status in ("submitted", "auto_submitted"):
        res = db.query(QuizResult).filter(QuizResult.attempt_id == attempt.id).first()
        return {
            "already_submitted": True,
            "auto_submitted": attempt.auto_submitted,
            "result_id": res.id if res else None,
            "attempt_id": attempt.id,
        }

    if utcnow() >= attempt.expires_at:
        res = finalize_and_evaluate_attempt(db, attempt.id, auto_submitted=True)
        return {
            "already_submitted": True,
            "auto_submitted": True,
            "result_id": res.id,
            "attempt_id": attempt.id,
            "message": "Time expired. Your quiz has been automatically submitted.",
        }

    return serialize_attempt_payload(db, attempt, quiz)


def _upsert_answer(db: Session, attempt: QuizAttempt, question_id: int, selected_option_id: int | None, allowed_qids: set):
    if question_id not in allowed_qids:
        raise HTTPException(status_code=400, detail="Question does not belong to this attempt.")
    if selected_option_id is not None:
        opt = (
            db.query(AnswerOption)
            .filter(AnswerOption.id == selected_option_id, AnswerOption.question_id == question_id)
            .first()
        )
        if not opt:
            raise HTTPException(status_code=400, detail="Invalid option for the specified question.")

    existing = (
        db.query(StudentAnswer)
        .filter(StudentAnswer.attempt_id == attempt.id, StudentAnswer.question_id == question_id)
        .first()
    )
    now = utcnow()
    if existing:
        existing.selected_option_id = selected_option_id
        existing.answered_at = now
    else:
        db.add(
            StudentAnswer(
                attempt_id=attempt.id,
                question_id=question_id,
                selected_option_id=selected_option_id,
                answered_at=now,
            )
        )


@router.post("/attempts/{attempt_id}/answer")
def save_single_answer(
    attempt_id: int,
    body: SaveAnswerRequest,
    db: Session = Depends(get_db),
    student: Student = Depends(require_student),
):
    attempt = (
        db.query(QuizAttempt)
        .filter(QuizAttempt.id == attempt_id, QuizAttempt.student_id == student.id)
        .first()
    )
    if not attempt:
        raise HTTPException(status_code=404, detail="Quiz attempt not found.")

    if attempt.status != "in_progress":
        raise HTTPException(status_code=409, detail="This quiz has already been submitted.")

    now = utcnow()
    if now >= attempt.expires_at:
        res = finalize_and_evaluate_attempt(db, attempt.id, auto_submitted=True)
        return {
            "expired": True,
            "result_id": res.id,
            "message": "Time expired. Quiz auto-submitted.",
        }

    allowed_qids = set(json.loads(attempt.question_order_json or "[]"))
    _upsert_answer(db, attempt, body.question_id, body.selected_option_id, allowed_qids)
    attempt.last_saved_at = now
    db.commit()

    return {
        "saved": True,
        "question_id": body.question_id,
        "selected_option_id": body.selected_option_id,
        "remaining_seconds": max(0, int((attempt.expires_at - utcnow()).total_seconds())),
    }


@router.post("/attempts/{attempt_id}/answers/bulk")
def save_bulk_answers(
    attempt_id: int,
    body: BulkSaveAnswersRequest,
    db: Session = Depends(get_db),
    student: Student = Depends(require_student),
):
    attempt = (
        db.query(QuizAttempt)
        .filter(QuizAttempt.id == attempt_id, QuizAttempt.student_id == student.id)
        .first()
    )
    if not attempt:
        raise HTTPException(status_code=404, detail="Quiz attempt not found.")

    if attempt.status != "in_progress":
        raise HTTPException(status_code=409, detail="This quiz has already been submitted.")

    now = utcnow()
    if now >= attempt.expires_at:
        res = finalize_and_evaluate_attempt(db, attempt.id, auto_submitted=True)
        return {"expired": True, "result_id": res.id}

    allowed_qids = set(json.loads(attempt.question_order_json or "[]"))
    for ans in body.answers:
        _upsert_answer(db, attempt, ans.question_id, ans.selected_option_id, allowed_qids)
    attempt.last_saved_at = now
    db.commit()

    return {
        "saved_count": len(body.answers),
        "remaining_seconds": max(0, int((attempt.expires_at - utcnow()).total_seconds())),
    }


@router.post("/attempts/{attempt_id}/submit")
def submit_attempt(
    attempt_id: int,
    request: Request,
    db: Session = Depends(get_db),
    student: Student = Depends(require_student),
):
    attempt = (
        db.query(QuizAttempt)
        .filter(QuizAttempt.id == attempt_id, QuizAttempt.student_id == student.id)
        .first()
    )
    if not attempt:
        raise HTTPException(status_code=404, detail="Quiz attempt not found.")

    auto_flag = utcnow() >= attempt.expires_at
    result = finalize_and_evaluate_attempt(
        db,
        attempt.id,
        auto_submitted=auto_flag,
        ip_address=get_client_ip(request),
    )

    return {
        "result_id": result.id,
        "attempt_id": attempt.id,
        "auto_submitted": attempt.auto_submitted,
        "obtained_marks": result.obtained_marks,
        "total_marks": result.total_marks,
        "percentage": result.percentage,
        "passed": result.passed,
        "completed_at": result.completed_at.isoformat() + "Z",
    }
