"""AI Question Generator routes with staging drafts & mandatory Admin approval."""
import json
import uuid
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from sqlalchemy.orm import Session

from app.ai.generator import AIGenerationError, generate_questions_with_ai
from app.auth.dependencies import get_client_ip, require_admin
from app.config import get_settings
from app.database import get_db
from app.models import Admin, AIQuestionDraft, AnswerOption, Question
from app.routes.questions import get_or_create_subject, get_or_create_topic
from app.schemas import AIApproveRequest, AIDraftUpdate, AIGenerateRequest
from app.services.activity_service import log_activity

router = APIRouter(prefix="/api/admin/ai", tags=["AI Question Generator"])


def _serialize_draft(d: AIQuestionDraft) -> dict:
    return {
        "id": d.id,
        "batch_id": d.batch_id,
        "subject_name": d.subject_name,
        "unit_name": d.unit_name,
        "topic_name": d.topic_name,
        "subtopic": d.subtopic or "",
        "question_text": d.question_text,
        "question_type": d.question_type,
        "difficulty": d.difficulty,
        "language": d.language,
        "options": json.loads(d.options_json or "[]"),
        "correct_label": d.correct_label,
        "explanation": d.explanation or "",
        "status": d.status,
        "source_provider": d.source_provider,
        "approved_question_id": d.approved_question_id,
        "created_at": d.created_at.isoformat() + "Z",
    }


@router.get("/status")
def get_ai_status(admin: Admin = Depends(require_admin)):
    """Report which AI provider mode is active without ever exposing API keys."""
    settings = get_settings()
    if settings.GEMINI_API_KEY and settings.AI_PROVIDER.lower() in ("auto", "gemini"):
        mode = f"Live AI (Gemini: {settings.GEMINI_MODEL})"
        live = True
    elif settings.OPENAI_API_KEY and settings.AI_PROVIDER.lower() in ("auto", "openai"):
        mode = f"Live AI (OpenAI-compatible: {settings.LLM_MODEL})"
        live = True
    elif settings.AI_ALLOW_DEMO_FALLBACK:
        mode = "Demo Template Fallback (set GEMINI_API_KEY or OPENAI_API_KEY in backend/.env for live LLM)"
        live = False
    else:
        mode = "Not configured"
        live = False
    return {"live_llm_configured": live, "mode": mode}


@router.post("/generate")
async def generate_draft_questions(
    body: AIGenerateRequest,
    request: Request,
    db: Session = Depends(get_db),
    admin: Admin = Depends(require_admin),
):
    # Fetch existing questions on this topic to avoid duplicates
    existing_qs = (
        db.query(Question.question_text)
        .filter(Question.is_active.is_(True))
        .order_by(Question.created_at.desc())
        .limit(40)
        .all()
    )
    existing_drafts = (
        db.query(AIQuestionDraft.question_text)
        .filter(AIQuestionDraft.topic_name.ilike(body.topic.strip()), AIQuestionDraft.status == "pending")
        .limit(20)
        .all()
    )
    avoid = [r[0] for r in existing_qs] + [r[0] for r in existing_drafts]

    try:
        generated, provider, distribution = await generate_questions_with_ai(
            subject_name=body.subject_name.strip(),
            unit_name=body.unit_name.strip(),
            topic=body.topic.strip(),
            subtopic=body.subtopic.strip() if body.subtopic else None,
            num_questions=body.num_questions,
            difficulty=body.difficulty,
            language=body.language.strip() or "English",
            easy_count=body.easy_count,
            medium_count=body.medium_count,
            hard_count=body.hard_count,
            avoid_questions=avoid,
        )
    except AIGenerationError as exc:
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=str(exc))

    batch_id = f"batch-{uuid.uuid4().hex[:12]}"
    subject = get_or_create_subject(db, body.subject_name.strip())

    created = []
    for item in generated:
        draft = AIQuestionDraft(
            batch_id=batch_id,
            subject_id=subject.id,
            subject_name=body.subject_name.strip(),
            unit_name=body.unit_name.strip(),
            topic_name=body.topic.strip(),
            subtopic=body.subtopic.strip() if body.subtopic else None,
            question_text=item["question_text"],
            question_type="MCQ",
            difficulty=item["difficulty"],
            language=body.language.strip() or "English",
            options_json=json.dumps(item["options"]),
            correct_label=item["correct_label"],
            explanation=item["explanation"],
            status="pending",
            source_provider=provider,
            created_by_admin_id=admin.id,
        )
        db.add(draft)
        created.append(draft)

    log_activity(
        db,
        actor_role="admin",
        actor_id=admin.id,
        actor_label=admin.username,
        action="ai_questions_generated",
        details=f"Generated {len(created)} drafts for '{body.topic}' via {provider}",
        ip_address=get_client_ip(request),
    )
    db.commit()
    for d in created:
        db.refresh(d)

    return {
        "batch_id": batch_id,
        "provider": provider,
        "requested_distribution": distribution,
        "generated_count": len(created),
        "drafts": [_serialize_draft(d) for d in created],
    }


@router.get("/drafts")
def list_drafts(
    status_filter: Optional[str] = Query(default="pending", alias="status"),
    batch_id: Optional[str] = Query(default=None),
    db: Session = Depends(get_db),
    admin: Admin = Depends(require_admin),
):
    q = db.query(AIQuestionDraft)
    if status_filter and status_filter != "all":
        q = q.filter(AIQuestionDraft.status == status_filter)
    if batch_id:
        q = q.filter(AIQuestionDraft.batch_id == batch_id)
    drafts = q.order_by(AIQuestionDraft.created_at.desc(), AIQuestionDraft.id).limit(200).all()
    return [_serialize_draft(d) for d in drafts]


@router.put("/drafts/{draft_id}")
def update_draft(
    draft_id: int,
    body: AIDraftUpdate,
    db: Session = Depends(get_db),
    admin: Admin = Depends(require_admin),
):
    draft = db.get(AIQuestionDraft, draft_id)
    if not draft:
        raise HTTPException(status_code=404, detail="Draft not found.")
    if draft.status == "approved":
        raise HTTPException(status_code=400, detail="Approved drafts must be edited in the Question Bank.")

    if body.question_text is not None:
        draft.question_text = body.question_text.strip()
    if body.difficulty is not None:
        draft.difficulty = body.difficulty
    if body.explanation is not None:
        draft.explanation = body.explanation.strip()
    if body.correct_label is not None:
        draft.correct_label = body.correct_label
    if body.options is not None:
        if len(body.options) != 4:
            raise HTTPException(status_code=400, detail="Must supply exactly 4 options (A, B, C, D).")
        draft.options_json = json.dumps(body.options)

    db.commit()
    db.refresh(draft)
    return _serialize_draft(draft)


@router.post("/drafts/{draft_id}/regenerate")
async def regenerate_single_draft(
    draft_id: int,
    db: Session = Depends(get_db),
    admin: Admin = Depends(require_admin),
):
    draft = db.get(AIQuestionDraft, draft_id)
    if not draft:
        raise HTTPException(status_code=404, detail="Draft not found.")
    if draft.status == "approved":
        raise HTTPException(status_code=400, detail="Cannot regenerate an already approved question.")

    siblings = (
        db.query(AIQuestionDraft.question_text)
        .filter(AIQuestionDraft.batch_id == draft.batch_id)
        .all()
    )
    avoid = [r[0] for r in siblings]

    try:
        items, provider, _ = await generate_questions_with_ai(
            subject_name=draft.subject_name,
            unit_name=draft.unit_name,
            topic=draft.topic_name,
            subtopic=draft.subtopic,
            num_questions=1,
            difficulty=draft.difficulty,
            language=draft.language,
            avoid_questions=avoid,
            seed_offset=draft.id,
        )
    except AIGenerationError as exc:
        raise HTTPException(status_code=502, detail=str(exc))

    item = items[0]
    draft.question_text = item["question_text"]
    draft.options_json = json.dumps(item["options"])
    draft.correct_label = item["correct_label"]
    draft.explanation = item["explanation"]
    draft.source_provider = provider
    db.commit()
    db.refresh(draft)
    return _serialize_draft(draft)


@router.delete("/drafts/{draft_id}")
def delete_draft(
    draft_id: int,
    db: Session = Depends(get_db),
    admin: Admin = Depends(require_admin),
):
    draft = db.get(AIQuestionDraft, draft_id)
    if not draft:
        raise HTTPException(status_code=404, detail="Draft not found.")
    db.delete(draft)
    db.commit()
    return {"message": "Draft deleted."}


@router.post("/approve")
def approve_drafts(
    body: AIApproveRequest,
    request: Request,
    db: Session = Depends(get_db),
    admin: Admin = Depends(require_admin),
):
    """Approve selected AI drafts and promote them into the official Question Bank."""
    drafts = (
        db.query(AIQuestionDraft)
        .filter(AIQuestionDraft.id.in_(body.draft_ids), AIQuestionDraft.status == "pending")
        .all()
    )
    if not drafts:
        raise HTTPException(status_code=400, detail="No pending drafts matched the provided IDs.")

    approved_ids = []
    for draft in drafts:
        options = json.loads(draft.options_json or "[]")
        if len(options) != 4 or draft.correct_label not in ("A", "B", "C", "D"):
            continue

        subject = get_or_create_subject(db, draft.subject_name)
        topic = get_or_create_topic(db, subject.id, draft.unit_name, draft.topic_name, draft.subtopic)

        question = Question(
            subject_id=subject.id,
            topic_id=topic.id,
            unit_name=draft.unit_name,
            question_text=draft.question_text,
            question_type="MCQ",
            difficulty=draft.difficulty,
            explanation=draft.explanation,
            language=draft.language,
            source="ai",
            is_approved=True,
            is_active=True,
            approved_by_admin_id=admin.id,
            created_by_admin_id=admin.id,
        )
        db.add(question)
        db.flush()

        for opt in options:
            lbl = opt.get("label")
            db.add(
                AnswerOption(
                    question_id=question.id,
                    option_label=lbl,
                    option_text=opt.get("text", ""),
                    is_correct=(lbl == draft.correct_label),
                )
            )

        draft.status = "approved"
        draft.approved_question_id = question.id
        approved_ids.append(question.id)

    log_activity(
        db,
        actor_role="admin",
        actor_id=admin.id,
        actor_label=admin.username,
        action="ai_questions_approved",
        details=f"Approved {len(approved_ids)} AI questions into Question Bank",
        ip_address=get_client_ip(request),
    )
    db.commit()
    return {
        "approved_count": len(approved_ids),
        "question_ids": approved_ids,
        "message": f"{len(approved_ids)} question(s) approved and saved to the Question Bank.",
    }
