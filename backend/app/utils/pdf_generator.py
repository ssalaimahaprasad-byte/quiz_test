"""PDF report generator using ReportLab for quiz reviews and analytics reports."""
import io
from datetime import datetime, timezone
from typing import Any, Dict, List
from xml.sax.saxutils import escape

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import cm
from reportlab.platypus import (
    HRFlowable,
    Paragraph,
    SimpleDocTemplate,
    Spacer,
    Table,
    TableStyle,
)


def _safe(text: Any) -> str:
    return escape(str(text if text is not None else ""))


def build_student_review_pdf(
    result_summary: Dict[str, Any],
    review_items: List[Dict[str, Any]],
    include_answers: bool = True,
    institution_name: str = "Smart AI Quiz Portal",
) -> bytes:
    """Generate a clean PDF of a student's quiz result and optional answer review."""
    buf = io.BytesIO()
    doc = SimpleDocTemplate(
        buf,
        pagesize=A4,
        leftMargin=1.6 * cm,
        rightMargin=1.6 * cm,
        topMargin=1.5 * cm,
        bottomMargin=1.5 * cm,
    )
    styles = getSampleStyleSheet()
    title_style = ParagraphStyle(
        "TitleCustom",
        parent=styles["Title"],
        fontSize=17,
        textColor=colors.HexColor("#1E3A8A"),
        spaceAfter=4,
    )
    subtitle_style = ParagraphStyle(
        "SubCustom",
        parent=styles["Normal"],
        fontSize=9.5,
        textColor=colors.HexColor("#475569"),
        spaceAfter=10,
    )
    heading_style = ParagraphStyle(
        "HeadingCustom",
        parent=styles["Heading2"],
        fontSize=12.5,
        textColor=colors.HexColor("#0F172A"),
        spaceBefore=12,
        spaceAfter=6,
    )
    q_style = ParagraphStyle(
        "QStyle",
        parent=styles["Normal"],
        fontSize=9.5,
        textColor=colors.HexColor("#0F172A"),
        leading=13,
        spaceAfter=4,
    )
    meta_style = ParagraphStyle(
        "MetaStyle",
        parent=styles["Normal"],
        fontSize=8.5,
        textColor=colors.HexColor("#334155"),
        leading=12,
    )

    elements = []
    elements.append(Paragraph(_safe(institution_name), title_style))
    elements.append(
        Paragraph(
            f"Quiz Result Report  |  Generated {datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M UTC')}",
            subtitle_style,
        )
    )
    elements.append(HRFlowable(width="100%", thickness=1, color=colors.HexColor("#CBD5E1")))
    elements.append(Spacer(1, 10))

    summary_data = [
        ["Student Name", _safe(result_summary.get("student_name")), "Student ID", _safe(result_summary.get("student_code"))],
        ["Quiz Title", _safe(result_summary.get("quiz_title")), "Completed At", _safe(result_summary.get("completed_at"))],
        ["Total Questions", str(result_summary.get("total_questions", 0)), "Correct Answers", str(result_summary.get("correct_answers", 0))],
        ["Incorrect Answers", str(result_summary.get("incorrect_answers", 0)), "Unanswered", str(result_summary.get("unanswered_questions", 0))],
        ["Obtained Marks", f"{result_summary.get('obtained_marks', 0)} / {result_summary.get('total_marks', 0)}", "Percentage", f"{result_summary.get('percentage', 0)}%"],
    ]
    summary_table = Table(summary_data, colWidths=[3.4 * cm, 5.5 * cm, 3.4 * cm, 5.5 * cm])
    summary_table.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (0, -1), colors.HexColor("#EFF6FF")),
                ("BACKGROUND", (2, 0), (2, -1), colors.HexColor("#EFF6FF")),
                ("FONTNAME", (0, 0), (0, -1), "Helvetica-Bold"),
                ("FONTNAME", (2, 0), (2, -1), "Helvetica-Bold"),
                ("FONTSIZE", (0, 0), (-1, -1), 9),
                ("TEXTCOLOR", (0, 0), (-1, -1), colors.HexColor("#0F172A")),
                ("GRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#CBD5E1")),
                ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                ("TOPPADDING", (0, 0), (-1, -1), 6),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
            ]
        )
    )
    elements.append(summary_table)

    if include_answers and review_items:
        elements.append(Spacer(1, 8))
        elements.append(Paragraph("Answer Review", heading_style))
        for idx, item in enumerate(review_items, start=1):
            status_label = (
                "Correct" if item.get("is_correct") is True
                else "Unanswered" if item.get("selected_option_text") in (None, "")
                else "Incorrect"
            )
            badge_color = (
                "#15803D" if status_label == "Correct"
                else "#64748B" if status_label == "Unanswered"
                else "#B91C1C"
            )
            elements.append(
                Paragraph(
                    f"<b>Q{idx}.</b> {_safe(item.get('question_text'))} "
                    f"<font color='{badge_color}'><b>[{status_label}]</b></font> "
                    f"<font color='#64748B'>({_safe(item.get('difficulty'))})</font>",
                    q_style,
                )
            )
            elements.append(
                Paragraph(
                    f"<b>Your Answer:</b> {_safe(item.get('selected_option_text') or 'Not answered')}<br/>"
                    f"<b>Correct Answer:</b> {_safe(item.get('correct_option_text'))}<br/>"
                    f"<b>Explanation:</b> {_safe(item.get('explanation') or 'N/A')}",
                    meta_style,
                )
            )
            elements.append(Spacer(1, 8))
            elements.append(HRFlowable(width="100%", thickness=0.4, color=colors.HexColor("#E2E8F0")))
            elements.append(Spacer(1, 6))

    doc.build(elements)
    return buf.getvalue()


def build_analytics_report_pdf(
    title: str,
    summary_stats: Dict[str, Any],
    rows: List[Dict[str, Any]],
    institution_name: str = "Smart AI Quiz Portal",
) -> bytes:
    """Generate a landscape PDF report of quiz results for admins."""
    buf = io.BytesIO()
    doc = SimpleDocTemplate(
        buf,
        pagesize=landscape(A4),
        leftMargin=1.3 * cm,
        rightMargin=1.3 * cm,
        topMargin=1.3 * cm,
        bottomMargin=1.3 * cm,
    )
    styles = getSampleStyleSheet()
    title_style = ParagraphStyle(
        "RepTitle",
        parent=styles["Title"],
        fontSize=16,
        textColor=colors.HexColor("#1E3A8A"),
        spaceAfter=4,
    )
    sub_style = ParagraphStyle(
        "RepSub",
        parent=styles["Normal"],
        fontSize=9,
        textColor=colors.HexColor("#475569"),
        spaceAfter=10,
    )

    elements = [
        Paragraph(_safe(f"{institution_name} - {title}"), title_style),
        Paragraph(
            f"Generated {datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M UTC')}  |  "
            f"Total Records: {summary_stats.get('total_attempts', len(rows))}  |  "
            f"Average: {summary_stats.get('average_percentage', 0)}%  |  "
            f"Highest: {summary_stats.get('highest_percentage', 0)}%  |  "
            f"Lowest: {summary_stats.get('lowest_percentage', 0)}%",
            sub_style,
        ),
    ]

    table_data = [["Student ID", "Student Name", "Dept / Year / Sec", "Quiz Title", "Correct", "Score", "%", "Status", "Completed"]]
    for r in rows[:500]:
        table_data.append([
            _safe(r.get("student_code")),
            _safe(r.get("student_name"))[:26],
            _safe(f"{r.get('department', '')} {r.get('year', '')}-{r.get('section', '')}"),
            _safe(r.get("quiz_title"))[:28],
            f"{r.get('correct_answers', 0)}/{r.get('total_questions', 0)}",
            f"{r.get('obtained_marks', 0)}/{r.get('total_marks', 0)}",
            f"{r.get('percentage', 0)}%",
            "Pass" if r.get("passed") else "Fail",
            _safe(str(r.get("completed_at", ""))[:16]),
        ])

    tbl = Table(table_data, repeatRows=1)
    tbl.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#1E3A8A")),
                ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
                ("FONTSIZE", (0, 0), (-1, -1), 7.8),
                ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#F8FAFC")]),
                ("GRID", (0, 0), (-1, -1), 0.35, colors.HexColor("#CBD5E1")),
                ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                ("TOPPADDING", (0, 0), (-1, -1), 4),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
            ]
        )
    )
    elements.append(tbl)
    doc.build(elements)
    return buf.getvalue()
