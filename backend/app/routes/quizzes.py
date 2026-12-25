"""Admin Quiz Management endpoints (CRUD, scheduling, publish/activate, participation)."""
from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy import func
from sqlalchemy.orm import Session, joinedload

from app.auth.dependencies import get_client_ip, require_admin
from app.database import get_db
from app.models import (
    Admin,
    Question,
    Quiz,
    QuizAssignment,
    QuizAttempt,
    QuizQuestion,
    QuizResult,
    Subject,
)
from app.schemas import QuizCreate, QuizUpdate
from app.services.activity_service import log_activity
from app.services.quiz_service import get_quiz_availability_status, randomization_note

router = APIRouter(prefix="/api/admin/quizzes", tags=["Quiz Management (Admin)"])


def _serialize_quiz(db: Session, quiz: Quiz, include_questions: bool = False) -> dict:
    pool_count = db.query(func.count(QuizQuestion.id)).filter(QuizQuestion.quiz_id == quiz.id).scalar() or 0
    attempts_count = db.query(func.count(QuizAttempt.id)).filter(QuizAttempt.quiz_id == quiz.id).scalar() or 0
    completed_count = db.query(func.count(QuizResult.id)).filter(QuizResult.quiz_id == quiz.id).scalar() or 0
    avg_pct = db.query(func.avg(QuizResult.percentage)).filter(QuizResult.quiz_id == quiz.id).scalar()

    unique_ok, rand_note = randomization_note(pool_count, quiz.total_questions)

    data = {
        "id": quiz.id,
        "title": quiz.title,
        "description": quiz.description or "",
        "instructions": quiz.instructions or "",
        "subject_id": quiz.subject_id,
        "subject_name": quiz.subject.name if quiz.subject else "",
        "topic_id": quiz.topic_id,
        "total_questions": quiz.total_questions,
        "pool_size": pool_count,
        "duration_minutes": quiz.duration_minutes,
        "max_marks": quiz.max_marks,
        "negative_marks": quiz.negative_marks,
        "pass_percentage": quiz.pass_percentage,
        "available_from": quiz.available_from.isoformat() + "Z" if quiz.available_from else None,
        "available_until": quiz.available_until.isoformat() + "Z" if quiz.available_until else None,
        "is_published": quiz.is_published,
        "is_active": quiz.is_active,
        "availability_status": get_quiz_availability_status(quiz),
        "randomize_questions": quiz.randomize_questions,
        "randomize_options": quiz.randomize_options,
        "allow_review": quiz.allow_review,
        "allow_retakes": quiz.allow_retakes,
        "assign_to_all": quiz.assign_to_all,
        "randomization_sufficient_for_200": unique_ok,
        "randomization_note": rand_note,
        "attempts_count": attempts_count,
        "completed_count": completed_count,
        "average_percentage": round(float(avg_pct), 2) if avg_pct is not None else 0.0,
        "created_at": quiz.created_at.isoformat() + "Z",
    }

    if include_questions:
        qq_rows = (
            db.query(QuizQuestion)
            .filter(QuizQuestion.quiz_id == quiz.id)
            .order_by(QuizQuestion.sort_order, QuizQuestion.id)
            .all()
        )
        data["question_ids"] = [qq.question_id for qq in qq_rows]
        assignments = (
            db.query(QuizAssignment)
            .filter(QuizAssignment.quiz_id == quiz.id)
            .all()
        )
        data["assignments"] = [
            {
                "student_id": a.student_id,
                "department": a.department,
                "year": a.year,
                "section": a.section,
            }
            for a in assignments
        ]

    return data


def _normalize_dt(dt):
    if dt is None:
        return None
    if dt.tzinfo is not None:
        from datetime import timezone
        return dt.astimezone(timezone.utc).replace(tzinfo=None)
    return dt


@router.get("")
def list_quizzes(
    db: Session = Depends(get_db),
    admin: Admin = Depends(require_admin),
):
    quizzes = (
        db.query(Quiz)
        .options(joinedload(Quiz.subject))
        .order_by(Quiz.created_at.desc())
        .all()
    )
    return [_serialize_quiz(db, q) for q in quizzes]


@router.get("/{quiz_id}")
def get_quiz(
    quiz_id: int,
    db: Session = Depends(get_db),
    admin: Admin = Depends(require_admin),
):
    quiz = db.query(Quiz).options(joinedload(Quiz.subject)).filter(Quiz.id == quiz_id).first()
    if not quiz:
        raise HTTPException(status_code=404, detail="Quiz not found.")
    return _serialize_quiz(db, quiz, include_questions=True)


@router.post("", status_code=status.HTTP_201_CREATED)
def create_quiz(
    body: QuizCreate,
    request: Request,
    db: Session = Depends(get_db),
    admin: Admin = Depends(require_admin),
):
    if not db.get(Subject, body.subject_id):
        raise HTTPException(status_code=404, detail="Subject not found.")

    unique_qids = list(dict.fromkeys(body.question_ids))
    approved_qs = (
        db.query(Question.id)
        .filter(
            Question.id.in_(unique_qids),
            Question.is_approved.is_(True),
            Question.is_active.is_(True),
        )
        .all()
    )
    valid_ids = {r[0] for r in approved_qs}
    if len(valid_ids) < body.total_questions:
        raise HTTPException(
            status_code=400,
            detail=f"Only {len(valid_ids)} approved active question(s) found; need at least {body.total_questions}.",
        )

    quiz = Quiz(
        title=body.title.strip(),
        description=body.description,
        instructions=body.instructions or "Read each question carefully. Your timer starts when you click Start Quiz and auto-submits when time runs out.",
        subject_id=body.subject_id,
        topic_id=body.topic_id,
        total_questions=body.total_questions,
        duration_minutes=body.duration_minutes,
        max_marks=body.max_marks,
        negative_marks=body.negative_marks,
        pass_percentage=body.pass_percentage,
        available_from=_normalize_dt(body.available_from),
        available_until=_normalize_dt(body.available_until),
        is_published=body.is_published,
        is_active=body.is_active,
        randomize_questions=body.randomize_questions,
        randomize_options=body.randomize_options,
        allow_review=body.allow_review,
        allow_retakes=body.allow_retakes,
        assign_to_all=body.assign_to_all,
        created_by_admin_id=admin.id,
    )
    db.add(quiz)
    db.flush()

    per_q_marks = round(float(body.max_marks) / float(body.total_questions), 4)
    for idx, qid in enumerate(unique_qids):
        if qid in valid_ids:
            db.add(
                QuizQuestion(
                    quiz_id=quiz.id,
                    question_id=qid,
                    marks=per_q_marks,
                    sort_order=idx,
                )
            )

    if not body.assign_to_all and body.assignments:
        for a in body.assignments:
            db.add(
                QuizAssignment(
                    quiz_id=quiz.id,
                    student_id=a.student_id,
                    department=a.department.strip() if a.department else None,
                    year=a.year.strip() if a.year else None,
                    section=a.section.strip() if a.section else None,
                )
            )

    log_activity(
        db,
        actor_role="admin",
        actor_id=admin.id,
        actor_label=admin.username,
        action="quiz_created",
        entity_type="quiz",
        entity_id=quiz.id,
        details=f"Created quiz '{quiz.title}' (pool={len(valid_ids)}, pick={quiz.total_questions})",
        ip_address=get_client_ip(request),
    )
    db.commit()
    quiz = db.query(Quiz).options(joinedload(Quiz.subject)).filter(Quiz.id == quiz.id).first()
    return _serialize_quiz(db, quiz, include_questions=True)


@router.put("/{quiz_id}")
def update_quiz(
    quiz_id: int,
    body: QuizUpdate,
    request: Request,
    db: Session = Depends(get_db),
    admin: Admin = Depends(require_admin),
):
    quiz = db.get(Quiz, quiz_id)
    if not quiz:
        raise HTTPException(status_code=404, detail="Quiz not found.")

    scalar_fields = (
        "title", "description", "instructions", "subject_id", "topic_id",
        "total_questions", "duration_minutes", "max_marks", "negative_marks",
        "pass_percentage", "is_published", "is_active", "randomize_questions",
        "randomize_options", "allow_review", "allow_retakes", "assign_to_all",
    )
    for field in scalar_fields:
        val = getattr(body, field)
        if val is not None:
            setattr(quiz, field, val.strip() if isinstance(val, str) and field == "title" else val)

    if body.available_from is not None:
        quiz.available_from = _normalize_dt(body.available_from)
    if body.available_until is not None:
        quiz.available_until = _normalize_dt(body.available_until)

    if body.question_ids is not None:
        unique_qids = list(dict.fromkeys(body.question_ids))
        valid_ids = {
            r[0]
            for r in db.query(Question.id)
            .filter(
                Question.id.in_(unique_qids),
                Question.is_approved.is_(True),
                Question.is_active.is_(True),
            )
            .all()
        }
        if len(valid_ids) < quiz.total_questions:
            raise HTTPException(
                status_code=400,
                detail=f"Selected pool has only {len(valid_ids)} valid approved questions; total_questions is {quiz.total_questions}.",
            )
        db.query(QuizQuestion).filter(QuizQuestion.quiz_id == quiz.id).delete()
        per_q_marks = round(float(quiz.max_marks) / float(quiz.total_questions), 4)
        for idx, qid in enumerate(unique_qids):
            if qid in valid_ids:
                db.add(QuizQuestion(quiz_id=quiz.id, question_id=qid, marks=per_q_marks, sort_order=idx))

    if body.assignments is not None:
        db.query(QuizAssignment).filter(QuizAssignment.quiz_id == quiz.id).delete()
        if not quiz.assign_to_all:
            for a in body.assignments:
                db.add(
                    QuizAssignment(
                        quiz_id=quiz.id,
                        student_id=a.student_id,
                        department=a.department.strip() if a.department else None,
                        year=a.year.strip() if a.year else None,
                        section=a.section.strip() if a.section else None,
                    )
                )

    log_activity(
        db,
        actor_role="admin",
        actor_id=admin.id,
        actor_label=admin.username,
        action="quiz_updated",
        entity_type="quiz",
        entity_id=quiz.id,
        details=f"Updated quiz '{quiz.title}'",
        ip_address=get_client_ip(request),
    )
    db.commit()
    quiz = db.query(Quiz).options(joinedload(Quiz.subject)).filter(Quiz.id == quiz.id).first()
    return _serialize_quiz(db, quiz, include_questions=True)


@router.patch("/{quiz_id}/toggle-publish")
def toggle_publish(
    quiz_id: int,
    request: Request,
    db: Session = Depends(get_db),
    admin: Admin = Depends(require_admin),
):
    quiz = db.get(Quiz, quiz_id)
    if not quiz:
        raise HTTPException(status_code=404, detail="Quiz not found.")
    quiz.is_published = not quiz.is_published
    log_activity(
        db,
        actor_role="admin",
        actor_id=admin.id,
        actor_label=admin.username,
        action="quiz_publish_toggled",
        entity_type="quiz",
        entity_id=quiz.id,
        details=f"'{quiz.title}' published={quiz.is_published}",
        ip_address=get_client_ip(request),
    )
    db.commit()
    return {"id": quiz.id, "is_published": quiz.is_published, "availability_status": get_quiz_availability_status(quiz)}


@router.patch("/{quiz_id}/toggle-active")
def toggle_active(
    quiz_id: int,
    request: Request,
    db: Session = Depends(get_db),
    admin: Admin = Depends(require_admin),
):
    quiz = db.get(Quiz, quiz_id)
    if not quiz:
        raise HTTPException(status_code=404, detail="Quiz not found.")
    quiz.is_active = not quiz.is_active
    db.commit()
    return {"id": quiz.id, "is_active": quiz.is_active, "availability_status": get_quiz_availability_status(quiz)}


@router.delete("/{quiz_id}")
def delete_quiz(
    quiz_id: int,
    request: Request,
    db: Session = Depends(get_db),
    admin: Admin = Depends(require_admin),
):
    quiz = db.get(Quiz, quiz_id)
    if not quiz:
        raise HTTPException(status_code=404, detail="Quiz not found.")
    title = quiz.title
    db.delete(quiz)
    log_activity(
        db,
        actor_role="admin",
        actor_id=admin.id,
        actor_label=admin.username,
        action="quiz_deleted",
        entity_type="quiz",
        entity_id=quiz_id,
        details=f"Deleted quiz '{title}'",
        ip_address=get_client_ip(request),
    )
    db.commit()
    return {"message": f"Quiz '{title}' deleted successfully."}
