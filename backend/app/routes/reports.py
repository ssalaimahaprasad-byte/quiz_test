"""Admin Excel & PDF report export endpoints."""
from typing import Optional

from fastapi import APIRouter, Depends, Query
from fastapi.responses import Response
from sqlalchemy.orm import Session

from app.auth.dependencies import require_admin
from app.database import get_db
from app.models import Admin, Quiz
from app.routes.results import _get_institution_name, query_filtered_results
from app.utils.excel_utils import build_excel_bytes
from app.utils.pdf_generator import build_analytics_report_pdf

router = APIRouter(prefix="/api/admin/reports", tags=["Reports (PDF / Excel)"])


@router.get("/results/excel")
def export_results_excel(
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
    headers = [
        "Student ID", "Student Name", "Register No", "Department", "Year", "Section",
        "Quiz Title", "Total Questions", "Correct", "Incorrect", "Unanswered",
        "Obtained Marks", "Total Marks", "Percentage (%)", "Status", "Completed At (UTC)",
    ]
    rows = [
        [
            r.student.student_id if r.student else "",
            r.student.full_name if r.student else "",
            r.student.register_number if r.student else "",
            r.student.department if r.student else "",
            r.student.year if r.student else "",
            r.student.section if r.student else "",
            r.quiz.title if r.quiz else "",
            r.total_questions,
            r.correct_answers,
            r.incorrect_answers,
            r.unanswered_questions,
            r.obtained_marks,
            r.total_marks,
            r.percentage,
            "Pass" if r.passed else "Fail",
            r.completed_at.strftime("%Y-%m-%d %H:%M:%S"),
        ]
        for r in results
    ]
    data = build_excel_bytes("Quiz Results", headers, rows)
    return Response(
        content=data,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": 'attachment; filename="quiz_results_report.xlsx"'},
    )


@router.get("/results/pdf")
def export_results_pdf(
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
    rows = [
        {
            "student_code": r.student.student_id if r.student else "",
            "student_name": r.student.full_name if r.student else "",
            "department": r.student.department if r.student else "",
            "year": r.student.year if r.student else "",
            "section": r.student.section if r.student else "",
            "quiz_title": r.quiz.title if r.quiz else "",
            "correct_answers": r.correct_answers,
            "total_questions": r.total_questions,
            "obtained_marks": r.obtained_marks,
            "total_marks": r.total_marks,
            "percentage": r.percentage,
            "passed": r.passed,
            "completed_at": r.completed_at.strftime("%Y-%m-%d %H:%M"),
        }
        for r in results
    ]
    pcts = [r["percentage"] for r in rows]
    summary = {
        "total_attempts": len(rows),
        "average_percentage": round(sum(pcts) / len(pcts), 2) if pcts else 0.0,
        "highest_percentage": max(pcts) if pcts else 0.0,
        "lowest_percentage": min(pcts) if pcts else 0.0,
    }
    quiz_label = "All Quizzes Results Report"
    if quiz_id:
        q = db.get(Quiz, quiz_id)
        if q:
            quiz_label = f"Results Report: {q.title}"
    pdf_bytes = build_analytics_report_pdf(
        quiz_label, summary, rows, institution_name=_get_institution_name(db)
    )
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={"Content-Disposition": 'attachment; filename="quiz_results_report.pdf"'},
    )
