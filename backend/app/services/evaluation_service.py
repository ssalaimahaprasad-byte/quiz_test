"""Automatic quiz evaluation and result calculation service (concurrency-safe)."""
import json
from typing import Optional

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, selectinload

from app.models import (
    AnswerOption,
    Question,
    Quiz,
    QuizAttempt,
    QuizQuestion,
    QuizResult,
    StudentAnswer,
)
from app.models.entities import utcnow
from app.services.activity_service import log_activity


def finalize_and_evaluate_attempt(
    db: Session,
    attempt_id: int,
    *,
    auto_submitted: bool = False,
    ip_address: Optional[str] = None,
) -> QuizResult:
    """Safely evaluate and finalize an attempt exactly once (idempotent under concurrency)."""
    query = db.query(QuizAttempt).filter(QuizAttempt.id == attempt_id)
    # On MySQL/PostgreSQL, acquire row-level lock to serialize simultaneous submit calls
    bind = db.get_bind()
    if bind is not None and bind.dialect.name in ("mysql", "postgresql"):
        query = query.with_for_update()

    attempt = query.first()
    if not attempt:
        raise ValueError("Quiz attempt not found.")

    # If already finalized, return existing result (prevents duplicate submissions)
    existing_result = db.query(QuizResult).filter(QuizResult.attempt_id == attempt.id).first()
    if existing_result:
        return existing_result

    now = utcnow()
    quiz = db.get(Quiz, attempt.quiz_id)
    if not quiz:
        raise ValueError("Quiz not found.")

    question_order = json.loads(attempt.question_order_json or "[]")
    total_questions = len(question_order)
    if total_questions == 0:
        raise ValueError("Attempt contains no assigned questions.")

    # Compute marks per question proportionally to quiz.max_marks
    qq_rows = (
        db.query(QuizQuestion)
        .filter(QuizQuestion.quiz_id == quiz.id, QuizQuestion.question_id.in_(question_order))
        .all()
    )
    marks_map = {qq.question_id: float(qq.marks) for qq in qq_rows}
    raw_total = sum(marks_map.get(qid, 1.0) for qid in question_order)
    scale = (float(quiz.max_marks) / raw_total) if raw_total > 0 else 1.0

    # Load correct options for assigned questions in one query
    questions = (
        db.query(Question)
        .options(selectinload(Question.options))
        .filter(Question.id.in_(question_order))
        .all()
    )
    correct_option_map = {}
    valid_options_map = {}
    for q in questions:
        valid_options_map[q.id] = {o.id for o in q.options}
        for o in q.options:
            if o.is_correct:
                correct_option_map[q.id] = o.id
                break

    # Load student answers
    answers = (
        db.query(StudentAnswer)
        .filter(StudentAnswer.attempt_id == attempt.id)
        .all()
    )
    answer_by_qid = {a.question_id: a for a in answers}

    correct_count = 0
    incorrect_count = 0
    unanswered_count = 0
    obtained_marks = 0.0
    negative_penalty = float(quiz.negative_marks or 0.0)

    for qid in question_order:
        q_marks = marks_map.get(qid, 1.0) * scale
        ans = answer_by_qid.get(qid)
        if not ans or not ans.selected_option_id or ans.selected_option_id not in valid_options_map.get(qid, set()):
            unanswered_count += 1
            if ans:
                ans.is_correct = False
                ans.marks_awarded = 0.0
            continue

        if ans.selected_option_id == correct_option_map.get(qid):
            correct_count += 1
            ans.is_correct = True
            ans.marks_awarded = round(q_marks, 4)
            obtained_marks += q_marks
        else:
            incorrect_count += 1
            ans.is_correct = False
            penalty = -negative_penalty if negative_penalty > 0 else 0.0
            ans.marks_awarded = round(penalty, 4)
            obtained_marks += penalty

    obtained_marks = round(max(0.0, obtained_marks), 2)
    total_marks = round(float(quiz.max_marks), 2)
    percentage = round((obtained_marks / total_marks) * 100.0, 2) if total_marks > 0 else 0.0
    passed = percentage >= float(quiz.pass_percentage or 40.0)

    attempt.status = "auto_submitted" if auto_submitted else "submitted"
    attempt.auto_submitted = auto_submitted
    attempt.submitted_at = now

    result = QuizResult(
        attempt_id=attempt.id,
        quiz_id=quiz.id,
        student_id=attempt.student_id,
        total_questions=total_questions,
        correct_answers=correct_count,
        incorrect_answers=incorrect_count,
        unanswered_questions=unanswered_count,
        total_marks=total_marks,
        obtained_marks=obtained_marks,
        percentage=percentage,
        passed=passed,
        completed_at=now,
    )
    db.add(result)

    log_activity(
        db,
        actor_role="student" if not auto_submitted else "system",
        actor_id=attempt.student_id,
        actor_label=f"student_id={attempt.student_id}",
        action="quiz_auto_submitted" if auto_submitted else "quiz_submitted",
        entity_type="quiz",
        entity_id=quiz.id,
        details=f"Attempt #{attempt.id}: {obtained_marks}/{total_marks} ({percentage}%)",
        ip_address=ip_address,
    )

    try:
        db.commit()
        db.refresh(result)
        return result
    except IntegrityError:
        db.rollback()
        existing = db.query(QuizResult).filter(QuizResult.attempt_id == attempt.id).first()
        if existing:
            return existing
        raise
