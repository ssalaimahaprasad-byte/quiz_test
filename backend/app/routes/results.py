"""Results, Optional Answer Review, PDF Download, and Admin Analytics endpoints."""
import json
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import Response
from sqlalchemy import or_
from sqlalchemy.orm import Session, joinedload, selectinload

from app.auth.dependencies import require_admin, require_student
from app.database import get_db
from app.models import (
    Admin,
    AppSetting,
    Question,
    Quiz,
    QuizAttempt,
    QuizResult,
    Student,
    StudentAnswer,
)
from app.utils.pdf_generator import build_student_review_pdf

router = APIRouter(prefix="/api", tags=["Results & Analytics"])


def _get_institution_name(db: Session) -> str:
    row = db.query(AppSetting).filter(AppSetting.setting_key == "institution_name").first()
    return row.setting_value if (row and row.setting_value) else "Smart AI Quiz Portal"


def _build_result_detail(db: Session, result: QuizResult, *, force_include_review: bool = False) -> dict:
    attempt = db.get(QuizAttempt, result.attempt_id)
    quiz = db.get(Quiz, result.quiz_id)
    student = db.get(Student, result.student_id)
    include_review = force_include_review or (bool(quiz.allow_review) if quiz else False)

    summary = {
        "result_id": result.id,
        "attempt_id": result.attempt_id,
        "quiz_id": result.quiz_id,
        "quiz_title": quiz.title if quiz else "",
        "student_name": student.full_name if student else "",
        "student_code": student.student_id if student else "",
        "register_number": student.register_number if student else "",
        "department": student.department if student else "",
        "year": student.year if student else "",
        "section": student.section if student else "",
        "total_questions": result.total_questions,
        "correct_answers": result.correct_answers,
        "incorrect_answers": result.incorrect_answers,
        "unanswered_questions": result.unanswered_questions,
        "total_marks": result.total_marks,
        "obtained_marks": result.obtained_marks,
        "percentage": result.percentage,
        "passed": result.passed,
        "allow_review": include_review,
        "auto_submitted": attempt.auto_submitted if attempt else False,
        "completed_at": result.completed_at.strftime("%Y-%m-%d %H:%M:%S UTC"),
        "completed_at_iso": result.completed_at.isoformat() + "Z",
    }

    review_items = []
    if include_review and attempt:
        q_order = json.loads(attempt.question_order_json or "[]")
        questions = (
            db.query(Question)
            .options(selectinload(Question.options))
            .filter(Question.id.in_(q_order))
            .all()
        )
        q_map = {q.id: q for q in questions}
        ans_map = {
            a.question_id: a
            for a in db.query(StudentAnswer).filter(StudentAnswer.attempt_id == attempt.id).all()
        }

        for idx, qid in enumerate(q_order, start=1):
            q = q_map.get(qid)
            if not q:
                continue
            opts = sorted(q.options, key=lambda o: o.option_label)
            opt_map = {o.id: o for o in opts}
            correct_opt = next((o for o in opts if o.is_correct), None)
            ans = ans_map.get(qid)
            sel_opt = opt_map.get(ans.selected_option_id) if (ans and ans.selected_option_id) else None
            review_items.append(
                {
                    "number": idx,
                    "question_id": q.id,
                    "question_text": q.question_text,
                    "difficulty": q.difficulty,
                    "options": [
                        {
                            "id": o.id,
                            "label": o.option_label,
                            "text": o.option_text,
                            "is_correct": o.is_correct,
                            "is_selected": bool(sel_opt and o.id == sel_opt.id),
                        }
                        for o in opts
                    ],
                    "selected_option_text": f"{sel_opt.option_label}. {sel_opt.option_text}" if sel_opt else None,
                    "correct_option_text": f"{correct_opt.option_label}. {correct_opt.option_text}" if correct_opt else "",
                    "is_correct": bool(ans.is_correct) if ans else False,
                    "marks_awarded": round(float(ans.marks_awarded or 0.0), 2) if ans else 0.0,
                    "explanation": q.explanation or "",
                }
            )

    return {"summary": summary, "review": review_items}


# ---------------------------------------------------------------------------
# Student-scoped result endpoints (STRICT ownership check!)
# ---------------------------------------------------------------------------
@router.get("/student/results/{result_id}")
def get_student_result(
    result_id: int,
    db: Session = Depends(get_db),
    student: Student = Depends(require_student),
):
    result = (
        db.query(QuizResult)
        .filter(QuizResult.id == result_id, QuizResult.student_id == student.id)
        .first()
    )
    if not result:
        raise HTTPException(status_code=404, detail="Result not found.")
    return _build_result_detail(db, result, force_include_review=False)


@router.get("/student/results/{result_id}/pdf")
def download_student_result_pdf(
    result_id: int,
    db: Session = Depends(get_db),
    student: Student = Depends(require_student),
):
    result = (
        db.query(QuizResult)
        .filter(QuizResult.id == result_id, QuizResult.student_id == student.id)
        .first()
    )
    if not result:
        raise HTTPException(status_code=404, detail="Result not found.")
    detail = _build_result_detail(db, result, force_include_review=False)
    pdf_bytes = build_student_review_pdf(
        detail["summary"],
        detail["review"],
        include_answers=detail["summary"]["allow_review"],
        institution_name=_get_institution_name(db),
    )
    filename = f"quiz_result_{student.student_id}_{result.id}.pdf"
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


# ---------------------------------------------------------------------------
# Admin results & analytics endpoints
# ---------------------------------------------------------------------------
def query_filtered_results(
    db: Session,
    *,
    search: Optional[str] = None,
    quiz_id: Optional[int] = None,
    department: Optional[str] = None,
    year: Optional[str] = None,
    section: Optional[str] = None,
):
    q = (
        db.query(QuizResult)
        .join(Student, QuizResult.student_id == Student.id)
        .join(Quiz, QuizResult.quiz_id == Quiz.id)
        .options(joinedload(QuizResult.student), joinedload(QuizResult.quiz))
    )
    if search and search.strip():
        term = f"%{search.strip()}%"
        q = q.filter(
            or_(
                Student.student_id.ilike(term),
                Student.full_name.ilike(term),
                Student.register_number.ilike(term),
            )
        )
    if quiz_id:
        q = q.filter(QuizResult.quiz_id == quiz_id)
    if department:
        q = q.filter(Student.department == department)
    if year:
        q = q.filter(Student.year == year)
    if section:
        q = q.filter(Student.section == section)
    return q.order_by(QuizResult.completed_at.desc()).all()


@router.get("/admin/results")
def list_admin_results(
    search: Optional[str] = Query(default=None),
    quiz_id: Optional[int] = Query(default=None),
    department: Optional[str] = Query(default=None),
    year: Optional[str] = Query(default=None),
    section: Optional[str] = Query(default=None),
    db: Session = Depends(get_db),
    admin: Admin = Depends(require_admin),
):
    results = query_filtered_results(
        db, search=search, quiz_id=quiz_id, department=department, year=year, section=section
    )

    items = [
        {
            "result_id": r.id,
            "attempt_id": r.attempt_id,
            "quiz_id": r.quiz_id,
            "quiz_title": r.quiz.title if r.quiz else "",
            "student_code": r.student.student_id if r.student else "",
            "student_name": r.student.full_name if r.student else "",
            "register_number": r.student.register_number if r.student else "",
            "department": r.student.department if r.student else "",
            "year": r.student.year if r.student else "",
            "section": r.student.section if r.student else "",
            "total_questions": r.total_questions,
            "correct_answers": r.correct_answers,
            "incorrect_answers": r.incorrect_answers,
            "unanswered_questions": r.unanswered_questions,
            "total_marks": r.total_marks,
            "obtained_marks": r.obtained_marks,
            "percentage": r.percentage,
            "passed": r.passed,
            "completed_at": r.completed_at.isoformat() + "Z",
        }
        for r in results
    ]

    pcts = [i["percentage"] for i in items]
    avg_pct = round(sum(pcts) / len(pcts), 2) if pcts else 0.0
    highest_pct = max(pcts) if pcts else 0.0
    lowest_pct = min(pcts) if pcts else 0.0
    pass_count = sum(1 for i in items if i["passed"])
    pass_rate = round((pass_count / len(items)) * 100, 1) if items else 0.0

    # Score distribution buckets for charts
    buckets = {"0-39": 0, "40-59": 0, "60-79": 0, "80-100": 0}
    quiz_avgs = {}
    for i in items:
        p = i["percentage"]
        if p < 40:
            buckets["0-39"] += 1
        elif p < 60:
            buckets["40-59"] += 1
        elif p < 80:
            buckets["60-79"] += 1
        else:
            buckets["80-100"] += 1
        qt = i["quiz_title"]
        quiz_avgs.setdefault(qt, []).append(p)

    quiz_comparison = [
        {"quiz_title": k, "average": round(sum(v) / len(v), 2), "attempts": len(v)}
        for k, v in quiz_avgs.items()
    ]

    return {
        "stats": {
            "total_attempts": len(items),
            "average_percentage": avg_pct,
            "highest_percentage": highest_pct,
            "lowest_percentage": lowest_pct,
            "pass_count": pass_count,
            "fail_count": len(items) - pass_count,
            "pass_rate": pass_rate,
        },
        "charts": {
            "score_buckets": buckets,
            "quiz_comparison": quiz_comparison,
        },
        "items": items,
    }


@router.get("/admin/results/{result_id}")
def get_admin_result_detail(
    result_id: int,
    db: Session = Depends(get_db),
    admin: Admin = Depends(require_admin),
):
    result = db.get(QuizResult, result_id)
    if not result:
        raise HTTPException(status_code=404, detail="Result not found.")
    return _build_result_detail(db, result, force_include_review=True)


@router.get("/admin/results/{result_id}/pdf")
def download_admin_result_pdf(
    result_id: int,
    db: Session = Depends(get_db),
    admin: Admin = Depends(require_admin),
):
    result = db.get(QuizResult, result_id)
    if not result:
        raise HTTPException(status_code=404, detail="Result not found.")
    detail = _build_result_detail(db, result, force_include_review=True)
    pdf_bytes = build_student_review_pdf(
        detail["summary"],
        detail["review"],
        include_answers=True,
        institution_name=_get_institution_name(db),
    )
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="result_review_{result_id}.pdf"'},
    )
