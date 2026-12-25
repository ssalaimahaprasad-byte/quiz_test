"""Quiz assignment, eligibility, randomization, and attempt lifecycle helpers."""
import json
import math
import secrets
from datetime import timedelta
from typing import Dict, List, Tuple

from sqlalchemy.orm import Session, selectinload

from app.models import (
    Question,
    Quiz,
    QuizAssignment,
    QuizAttempt,
    QuizQuestion,
    Student,
)
from app.models.entities import utcnow


def is_student_eligible_for_quiz(db: Session, quiz: Quiz, student: Student) -> bool:
    """Check whether a student is assigned to a quiz."""
    if quiz.assign_to_all:
        return True

    assignments = (
        db.query(QuizAssignment)
        .filter(QuizAssignment.quiz_id == quiz.id)
        .all()
    )
    if not assignments:
        return False

    for a in assignments:
        if a.student_id and a.student_id == student.id:
            return True
        # Group match: every populated criterion must match the student
        has_group_filter = any([a.department, a.year, a.section])
        if has_group_filter:
            dept_ok = not a.department or a.department.lower() == student.department.lower()
            year_ok = not a.year or a.year.lower() == student.year.lower()
            sec_ok = not a.section or a.section.lower() == student.section.lower()
            if dept_ok and year_ok and sec_ok:
                return True
    return False


def get_quiz_availability_status(quiz: Quiz) -> str:
    """Return 'draft' | 'inactive' | 'upcoming' | 'expired' | 'available'."""
    if not quiz.is_published:
        return "draft"
    if not quiz.is_active:
        return "inactive"
    now = utcnow()
    if quiz.available_from and now < quiz.available_from:
        return "upcoming"
    if quiz.available_until and now > quiz.available_until:
        return "expired"
    return "available"


def randomization_note(pool_size: int, total_questions: int) -> Tuple[bool, str]:
    """Honestly report whether pool supports high diversity across ~200 concurrent students."""
    if total_questions <= 0:
        return False, "No questions configured."
    if pool_size > total_questions:
        # Combinations C(pool_size, total_questions)
        combos = math.comb(pool_size, total_questions)
        if combos >= 200:
            return True, f"Pool of {pool_size} questions provides {combos:,} unique combinations."
        return (
            False,
            f"Pool of {pool_size} questions provides only {combos} unique combinations (below 200); sequence order and option order are still randomized per student.",
        )
    return (
        False,
        f"Pool size ({pool_size}) equals quiz length ({total_questions}). Every student gets the same questions in a randomized order with randomized options; add more questions to the pool for unique question subsets.",
    )


def create_randomized_attempt(
    db: Session,
    quiz: Quiz,
    student: Student,
    attempt_number: int,
) -> QuizAttempt:
    """Create a new QuizAttempt with server-generated timer and persisted randomized sequence."""
    qq_rows = (
        db.query(QuizQuestion)
        .join(Question, QuizQuestion.question_id == Question.id)
        .filter(
            QuizQuestion.quiz_id == quiz.id,
            Question.is_approved.is_(True),
            Question.is_active.is_(True),
        )
        .order_by(QuizQuestion.sort_order, QuizQuestion.id)
        .all()
    )
    pool_qids = list(dict.fromkeys(qq.question_id for qq in qq_rows))
    if not pool_qids:
        raise ValueError("This quiz has no approved active questions.")

    rng = secrets.SystemRandom()
    count_to_pick = min(quiz.total_questions, len(pool_qids))

    if quiz.randomize_questions:
        selected_qids = rng.sample(pool_qids, k=count_to_pick)
        rng.shuffle(selected_qids)
    else:
        selected_qids = pool_qids[:count_to_pick]

    # Fetch options for selected questions to randomize option ordering
    questions = (
        db.query(Question)
        .options(selectinload(Question.options))
        .filter(Question.id.in_(selected_qids))
        .all()
    )
    option_order_map: Dict[str, List[int]] = {}
    for q in questions:
        opt_ids = [o.id for o in sorted(q.options, key=lambda x: x.option_label)]
        if quiz.randomize_options:
            rng.shuffle(opt_ids)
        option_order_map[str(q.id)] = opt_ids

    started_at = utcnow()
    expires_at = started_at + timedelta(minutes=quiz.duration_minutes)

    attempt = QuizAttempt(
        quiz_id=quiz.id,
        student_id=student.id,
        attempt_number=attempt_number,
        status="in_progress",
        question_order_json=json.dumps(selected_qids),
        option_order_json=json.dumps(option_order_map),
        started_at=started_at,
        expires_at=expires_at,
        auto_submitted=False,
    )
    db.add(attempt)
    db.commit()
    db.refresh(attempt)
    return attempt


def serialize_attempt_payload(db: Session, attempt: QuizAttempt, quiz: Quiz) -> dict:
    """Return active quiz questions WITHOUT exposing correct answers or explanations."""
    question_order: List[int] = json.loads(attempt.question_order_json or "[]")
    option_order_map: Dict[str, List[int]] = json.loads(attempt.option_order_json or "{}")

    questions = (
        db.query(Question)
        .options(selectinload(Question.options))
        .filter(Question.id.in_(question_order))
        .all()
    )
    q_by_id = {q.id: q for q in questions}

    saved_answers = {
        a.question_id: a.selected_option_id
        for a in attempt.answers
    }

    display_labels = ["A", "B", "C", "D"]
    serialized_questions = []
    for index, qid in enumerate(question_order, start=1):
        q = q_by_id.get(qid)
        if not q:
            continue
        opt_by_id = {o.id: o for o in q.options}
        ordered_ids = option_order_map.get(str(qid), [o.id for o in q.options])
        options_out = []
        for opt_idx, oid in enumerate(ordered_ids):
            opt = opt_by_id.get(oid)
            if not opt:
                continue
            options_out.append(
                {
                    "id": opt.id,
                    "display_label": display_labels[opt_idx] if opt_idx < 4 else opt.option_label,
                    "option_text": opt.option_text,
                }
            )
        serialized_questions.append(
            {
                "number": index,
                "question_id": q.id,
                "question_text": q.question_text,
                "difficulty": q.difficulty,
                "options": options_out,
                "selected_option_id": saved_answers.get(q.id),
            }
        )

    now = utcnow()
    remaining_seconds = max(0, int((attempt.expires_at - now).total_seconds()))

    return {
        "attempt_id": attempt.id,
        "quiz_id": quiz.id,
        "quiz_title": quiz.title,
        "instructions": quiz.instructions or "",
        "duration_minutes": quiz.duration_minutes,
        "max_marks": quiz.max_marks,
        "negative_marks": quiz.negative_marks,
        "total_questions": len(serialized_questions),
        "status": attempt.status,
        "started_at": attempt.started_at.isoformat() + "Z",
        "expires_at": attempt.expires_at.isoformat() + "Z",
        "server_time": now.isoformat() + "Z",
        "remaining_seconds": remaining_seconds,
        "questions": serialized_questions,
    }
