"""Subjects, Topics, and Question Bank management endpoints."""
from typing import Optional

from fastapi import APIRouter, Depends, File, HTTPException, Query, Request, UploadFile, status
from fastapi.responses import Response
from sqlalchemy import or_
from sqlalchemy.orm import Session, selectinload

from app.auth.dependencies import get_client_ip, require_admin
from app.database import get_db
from app.models import Admin, AnswerOption, Question, Subject, Topic
from app.schemas import QuestionCreate, QuestionUpdate, SubjectCreate, TopicCreate
from app.services.activity_service import log_activity
from app.utils.excel_utils import build_excel_bytes, parse_tabular_upload

router = APIRouter(prefix="/api/admin", tags=["Subjects, Topics & Question Bank"])


def get_or_create_subject(db: Session, name: str) -> Subject:
    clean = name.strip()
    subj = db.query(Subject).filter(Subject.name.ilike(clean)).first()
    if subj:
        return subj
    subj = Subject(name=clean)
    db.add(subj)
    db.flush()
    return subj


def get_or_create_topic(
    db: Session, subject_id: int, unit_name: str, topic_name: str, subtopic: Optional[str] = None
) -> Topic:
    u_clean = (unit_name or "General").strip()
    t_clean = (topic_name or "General").strip()
    topic = (
        db.query(Topic)
        .filter(
            Topic.subject_id == subject_id,
            Topic.unit_name.ilike(u_clean),
            Topic.name.ilike(t_clean),
        )
        .first()
    )
    if topic:
        return topic
    topic = Topic(subject_id=subject_id, unit_name=u_clean, name=t_clean, subtopic=subtopic)
    db.add(topic)
    db.flush()
    return topic


def _serialize_question(q: Question) -> dict:
    correct_opt = next((o for o in q.options if o.is_correct), None)
    return {
        "id": q.id,
        "subject_id": q.subject_id,
        "subject_name": q.subject.name if q.subject else "",
        "topic_id": q.topic_id,
        "unit_name": q.unit_name or (q.topic.unit_name if q.topic else ""),
        "topic_name": q.topic.name if q.topic else "",
        "question_text": q.question_text,
        "question_type": q.question_type,
        "difficulty": q.difficulty,
        "explanation": q.explanation or "",
        "language": q.language,
        "source": q.source,
        "is_approved": q.is_approved,
        "is_active": q.is_active,
        "correct_label": correct_opt.option_label if correct_opt else "",
        "options": [
            {
                "id": o.id,
                "option_label": o.option_label,
                "option_text": o.option_text,
                "is_correct": o.is_correct,
            }
            for o in sorted(q.options, key=lambda x: x.option_label)
        ],
        "created_at": q.created_at.isoformat() + "Z",
    }


# ---------------------------------------------------------------------------
# Subjects & Topics
# ---------------------------------------------------------------------------
@router.get("/subjects")
def list_subjects(db: Session = Depends(get_db), admin: Admin = Depends(require_admin)):
    subjects = db.query(Subject).order_by(Subject.name).all()
    topics = db.query(Topic).order_by(Topic.unit_name, Topic.name).all()
    by_subj = {}
    for t in topics:
        by_subj.setdefault(t.subject_id, []).append(
            {
                "id": t.id,
                "unit_name": t.unit_name,
                "name": t.name,
                "subtopic": t.subtopic,
            }
        )
    return [
        {
            "id": s.id,
            "name": s.name,
            "code": s.code,
            "description": s.description,
            "topics": by_subj.get(s.id, []),
        }
        for s in subjects
    ]


@router.post("/subjects", status_code=status.HTTP_201_CREATED)
def create_subject(
    body: SubjectCreate,
    db: Session = Depends(get_db),
    admin: Admin = Depends(require_admin),
):
    if db.query(Subject).filter(Subject.name.ilike(body.name.strip())).first():
        raise HTTPException(status_code=409, detail="Subject already exists.")
    s = Subject(name=body.name.strip(), code=body.code, description=body.description)
    db.add(s)
    db.commit()
    db.refresh(s)
    return {"id": s.id, "name": s.name, "code": s.code, "description": s.description}


@router.post("/topics", status_code=status.HTTP_201_CREATED)
def create_topic(
    body: TopicCreate,
    db: Session = Depends(get_db),
    admin: Admin = Depends(require_admin),
):
    if not db.get(Subject, body.subject_id):
        raise HTTPException(status_code=404, detail="Subject not found.")
    t = get_or_create_topic(db, body.subject_id, body.unit_name, body.name, body.subtopic)
    db.commit()
    db.refresh(t)
    return {"id": t.id, "subject_id": t.subject_id, "unit_name": t.unit_name, "name": t.name, "subtopic": t.subtopic}


# ---------------------------------------------------------------------------
# Question Bank
# ---------------------------------------------------------------------------
@router.get("/questions")
def list_questions(
    search: Optional[str] = Query(default=None),
    subject_id: Optional[int] = Query(default=None),
    topic_id: Optional[int] = Query(default=None),
    unit_name: Optional[str] = Query(default=None),
    difficulty: Optional[str] = Query(default=None),
    source: Optional[str] = Query(default=None),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=50, ge=1, le=500),
    db: Session = Depends(get_db),
    admin: Admin = Depends(require_admin),
):
    q = (
        db.query(Question)
        .options(
            selectinload(Question.options),
            selectinload(Question.subject),
            selectinload(Question.topic),
        )
        .filter(Question.is_approved.is_(True), Question.is_active.is_(True))
    )
    if search and search.strip():
        term = f"%{search.strip()}%"
        q = q.filter(or_(Question.question_text.ilike(term), Question.explanation.ilike(term)))
    if subject_id:
        q = q.filter(Question.subject_id == subject_id)
    if topic_id:
        q = q.filter(Question.topic_id == topic_id)
    if unit_name:
        q = q.filter(Question.unit_name == unit_name)
    if difficulty:
        q = q.filter(Question.difficulty == difficulty)
    if source:
        q = q.filter(Question.source == source)

    total = q.count()
    items = (
        q.order_by(Question.created_at.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
        .all()
    )
    return {
        "total": total,
        "page": page,
        "page_size": page_size,
        "items": [_serialize_question(item) for item in items],
    }


@router.post("/questions", status_code=status.HTTP_201_CREATED)
def create_question(
    body: QuestionCreate,
    request: Request,
    db: Session = Depends(get_db),
    admin: Admin = Depends(require_admin),
):
    if body.subject_id:
        subject = db.get(Subject, body.subject_id)
        if not subject:
            raise HTTPException(status_code=404, detail="Subject not found.")
    else:
        subject = get_or_create_subject(db, body.subject_name or "General")

    topic_id = body.topic_id
    unit_name = body.unit_name
    if not topic_id and body.topic_name:
        topic = get_or_create_topic(db, subject.id, unit_name or "General", body.topic_name)
        topic_id = topic.id
        unit_name = topic.unit_name
    elif topic_id:
        t = db.get(Topic, topic_id)
        if t and not unit_name:
            unit_name = t.unit_name

    question = Question(
        subject_id=subject.id,
        topic_id=topic_id,
        unit_name=unit_name,
        question_text=body.question_text.strip(),
        question_type=body.question_type,
        difficulty=body.difficulty,
        explanation=body.explanation,
        language=body.language,
        source="manual",
        is_approved=True,
        is_active=True,
        approved_by_admin_id=admin.id,
        created_by_admin_id=admin.id,
    )
    db.add(question)
    db.flush()

    for opt in body.options:
        db.add(
            AnswerOption(
                question_id=question.id,
                option_label=opt.option_label,
                option_text=opt.option_text.strip(),
                is_correct=opt.is_correct,
            )
        )

    log_activity(
        db,
        actor_role="admin",
        actor_id=admin.id,
        actor_label=admin.username,
        action="question_created",
        entity_type="question",
        entity_id=question.id,
        details=f"Added {body.difficulty} question in {subject.name}",
        ip_address=get_client_ip(request),
    )
    db.commit()

    saved = (
        db.query(Question)
        .options(selectinload(Question.options), selectinload(Question.subject), selectinload(Question.topic))
        .filter(Question.id == question.id)
        .first()
    )
    return _serialize_question(saved)


@router.put("/questions/{id}")
def update_question(
    id: int,
    body: QuestionUpdate,
    request: Request,
    db: Session = Depends(get_db),
    admin: Admin = Depends(require_admin),
):
    question = (
        db.query(Question)
        .options(selectinload(Question.options))
        .filter(Question.id == id)
        .first()
    )
    if not question:
        raise HTTPException(status_code=404, detail="Question not found.")

    for field in ("subject_id", "topic_id", "unit_name", "question_text", "difficulty", "explanation", "language", "is_active"):
        val = getattr(body, field)
        if val is not None:
            setattr(question, field, val.strip() if isinstance(val, str) else val)

    if body.options is not None:
        opt_by_label = {o.option_label: o for o in question.options}
        for incoming in body.options:
            existing = opt_by_label.get(incoming.option_label)
            if existing:
                existing.option_text = incoming.option_text.strip()
                existing.is_correct = incoming.is_correct
            else:
                db.add(
                    AnswerOption(
                        question_id=question.id,
                        option_label=incoming.option_label,
                        option_text=incoming.option_text.strip(),
                        is_correct=incoming.is_correct,
                    )
                )

    log_activity(
        db,
        actor_role="admin",
        actor_id=admin.id,
        actor_label=admin.username,
        action="question_updated",
        entity_type="question",
        entity_id=question.id,
        ip_address=get_client_ip(request),
    )
    db.commit()

    refreshed = (
        db.query(Question)
        .options(selectinload(Question.options), selectinload(Question.subject), selectinload(Question.topic))
        .filter(Question.id == id)
        .first()
    )
    return _serialize_question(refreshed)


@router.delete("/questions/{id}")
def delete_question(
    id: int,
    request: Request,
    db: Session = Depends(get_db),
    admin: Admin = Depends(require_admin),
):
    question = db.get(Question, id)
    if not question:
        raise HTTPException(status_code=404, detail="Question not found.")
    db.delete(question)
    log_activity(
        db,
        actor_role="admin",
        actor_id=admin.id,
        actor_label=admin.username,
        action="question_deleted",
        entity_type="question",
        entity_id=id,
        ip_address=get_client_ip(request),
    )
    db.commit()
    return {"message": "Question deleted successfully."}


@router.post("/questions/import")
async def import_questions(
    request: Request,
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
    admin: Admin = Depends(require_admin),
):
    content = await file.read()
    rows = parse_tabular_upload(file.filename or "questions.csv", content)
    if not rows:
        raise HTTPException(status_code=400, detail="No valid rows found in file.")

    imported = 0
    skipped = []
    for idx, row in enumerate(rows, start=2):
        q_text = row.get("question") or row.get("question_text") or ""
        a = row.get("option_a") or row.get("a") or ""
        b = row.get("option_b") or row.get("b") or ""
        c = row.get("option_c") or row.get("c") or ""
        d = row.get("option_d") or row.get("d") or ""
        correct = (row.get("correct_answer") or row.get("correct") or row.get("answer") or "").upper()[:1]
        diff = (row.get("difficulty") or "Medium").capitalize()
        if diff not in ("Easy", "Medium", "Hard"):
            diff = "Medium"
        if not (q_text and a and b and c and d and correct in ("A", "B", "C", "D")):
            skipped.append({"row": idx, "reason": "Missing question, options A-D, or valid correct_answer"})
            continue

        subject = get_or_create_subject(db, row.get("subject") or row.get("subject_name") or "General")
        unit_name = row.get("unit") or row.get("unit_name") or "General"
        topic_name = row.get("topic") or row.get("topic_name") or "General"
        topic = get_or_create_topic(db, subject.id, unit_name, topic_name)

        q = Question(
            subject_id=subject.id,
            topic_id=topic.id,
            unit_name=unit_name,
            question_text=q_text,
            question_type="MCQ",
            difficulty=diff,
            explanation=row.get("explanation") or "",
            language=row.get("language") or "English",
            source="import",
            is_approved=True,
            is_active=True,
            approved_by_admin_id=admin.id,
            created_by_admin_id=admin.id,
        )
        db.add(q)
        db.flush()
        for lbl, txt in (("A", a), ("B", b), ("C", c), ("D", d)):
            db.add(AnswerOption(question_id=q.id, option_label=lbl, option_text=txt, is_correct=(lbl == correct)))
        imported += 1

    log_activity(
        db,
        actor_role="admin",
        actor_id=admin.id,
        actor_label=admin.username,
        action="questions_imported",
        details=f"Imported {imported} questions, skipped {len(skipped)}",
        ip_address=get_client_ip(request),
    )
    db.commit()
    return {"imported_count": imported, "skipped_count": len(skipped), "skipped": skipped}


@router.get("/questions/export")
def export_questions(
    subject_id: Optional[int] = Query(default=None),
    difficulty: Optional[str] = Query(default=None),
    db: Session = Depends(get_db),
    admin: Admin = Depends(require_admin),
):
    q = (
        db.query(Question)
        .options(selectinload(Question.options), selectinload(Question.subject), selectinload(Question.topic))
        .filter(Question.is_approved.is_(True), Question.is_active.is_(True))
    )
    if subject_id:
        q = q.filter(Question.subject_id == subject_id)
    if difficulty:
        q = q.filter(Question.difficulty == difficulty)
    questions = q.order_by(Question.subject_id, Question.id).all()

    headers = ["Subject", "Unit", "Topic", "Difficulty", "Question", "Option A", "Option B", "Option C", "Option D", "Correct Answer", "Explanation", "Source"]
    rows = []
    for item in questions:
        opts = {o.option_label: o for o in item.options}
        correct = next((o.option_label for o in item.options if o.is_correct), "")
        rows.append([
            item.subject.name if item.subject else "",
            item.unit_name or "",
            item.topic.name if item.topic else "",
            item.difficulty,
            item.question_text,
            opts.get("A").option_text if "A" in opts else "",
            opts.get("B").option_text if "B" in opts else "",
            opts.get("C").option_text if "C" in opts else "",
            opts.get("D").option_text if "D" in opts else "",
            correct,
            item.explanation or "",
            item.source,
        ])
    data = build_excel_bytes("Question Bank", headers, rows)
    return Response(
        content=data,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": 'attachment; filename="question_bank_export.xlsx"'},
    )
