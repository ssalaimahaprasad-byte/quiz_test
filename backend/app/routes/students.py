"""Admin-only Student Management endpoints (CRUD, credentials, CSV/Excel import & export)."""
from typing import Optional

from fastapi import APIRouter, Depends, File, HTTPException, Query, Request, UploadFile, status
from fastapi.responses import Response
from sqlalchemy import or_
from sqlalchemy.orm import Session

from app.auth.dependencies import get_client_ip, require_admin
from app.auth.security import hash_password
from app.database import get_db
from app.models import Admin, Student
from app.schemas import StudentCreate, StudentOut, StudentResetPasswordRequest, StudentUpdate
from app.services.activity_service import log_activity
from app.utils.excel_utils import build_excel_bytes, parse_tabular_upload
from app.utils.id_generator import generate_secure_password, generate_unique_student_id

router = APIRouter(prefix="/api/admin/students", tags=["Student Management (Admin Only)"])


@router.get("")
def list_students(
    search: Optional[str] = Query(default=None),
    department: Optional[str] = Query(default=None),
    year: Optional[str] = Query(default=None),
    section: Optional[str] = Query(default=None),
    is_active: Optional[bool] = Query(default=None),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=50, ge=1, le=500),
    db: Session = Depends(get_db),
    admin: Admin = Depends(require_admin),
):
    q = db.query(Student)
    if search and search.strip():
        term = f"%{search.strip()}%"
        q = q.filter(
            or_(
                Student.student_id.ilike(term),
                Student.full_name.ilike(term),
                Student.register_number.ilike(term),
                Student.email.ilike(term),
            )
        )
    if department:
        q = q.filter(Student.department == department)
    if year:
        q = q.filter(Student.year == year)
    if section:
        q = q.filter(Student.section == section)
    if is_active is not None:
        q = q.filter(Student.is_active.is_(is_active))

    total = q.count()
    items = (
        q.order_by(Student.created_at.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
        .all()
    )

    departments = sorted({r[0] for r in db.query(Student.department).distinct().all() if r[0]})
    years = sorted({r[0] for r in db.query(Student.year).distinct().all() if r[0]})
    sections = sorted({r[0] for r in db.query(Student.section).distinct().all() if r[0]})

    return {
        "total": total,
        "page": page,
        "page_size": page_size,
        "filters": {"departments": departments, "years": years, "sections": sections},
        "items": [StudentOut.model_validate(s).model_dump() for s in items],
    }


@router.get("/generate-credentials")
def preview_generated_credentials(
    department: str = Query(default="STU"),
    year: str = Query(default=""),
    db: Session = Depends(get_db),
    admin: Admin = Depends(require_admin),
):
    return {
        "student_id": generate_unique_student_id(db, department=department, year=year),
        "password": generate_secure_password(10),
    }


@router.post("", status_code=status.HTTP_201_CREATED)
def create_student(
    body: StudentCreate,
    request: Request,
    db: Session = Depends(get_db),
    admin: Admin = Depends(require_admin),
):
    student_code = body.student_id or generate_unique_student_id(
        db, department=body.department, year=body.year
    )
    initial_password = body.password or generate_secure_password(10)

    if db.query(Student).filter(Student.student_id == student_code).first():
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Student ID '{student_code}' already exists.",
        )
    if db.query(Student).filter(Student.register_number == body.register_number).first():
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Register number '{body.register_number}' already exists.",
        )

    student = Student(
        student_id=student_code,
        full_name=body.full_name,
        register_number=body.register_number,
        email=body.email.strip() if body.email else None,
        department=body.department,
        year=body.year,
        section=body.section,
        password_hash=hash_password(initial_password),
        is_active=body.is_active,
        must_change_password=False,
        created_by_admin_id=admin.id,
    )
    db.add(student)
    db.flush()

    log_activity(
        db,
        actor_role="admin",
        actor_id=admin.id,
        actor_label=admin.username,
        action="student_created",
        entity_type="student",
        entity_id=student.id,
        details=f"Created student {student.student_id} ({student.full_name})",
        ip_address=get_client_ip(request),
    )
    db.commit()
    db.refresh(student)

    # Return plain initial password ONCE at creation so admin can share it securely
    return {
        "student": StudentOut.model_validate(student).model_dump(),
        "credentials": {
            "student_id": student.student_id,
            "initial_password": initial_password,
            "note": "Share these credentials securely with the student. The password is stored hashed and cannot be viewed again.",
        },
    }


@router.put("/{id}")
def update_student(
    id: int,
    body: StudentUpdate,
    request: Request,
    db: Session = Depends(get_db),
    admin: Admin = Depends(require_admin),
):
    student = db.get(Student, id)
    if not student:
        raise HTTPException(status_code=404, detail="Student not found.")

    if body.register_number and body.register_number != student.register_number:
        exists = (
            db.query(Student)
            .filter(Student.register_number == body.register_number, Student.id != id)
            .first()
        )
        if exists:
            raise HTTPException(status_code=409, detail="Register number already in use.")
        student.register_number = body.register_number

    for field in ("full_name", "email", "department", "year", "section", "is_active"):
        val = getattr(body, field)
        if val is not None:
            setattr(student, field, val)

    log_activity(
        db,
        actor_role="admin",
        actor_id=admin.id,
        actor_label=admin.username,
        action="student_updated",
        entity_type="student",
        entity_id=student.id,
        details=f"Updated student {student.student_id}",
        ip_address=get_client_ip(request),
    )
    db.commit()
    db.refresh(student)
    return StudentOut.model_validate(student).model_dump()


@router.post("/{id}/reset-password")
def reset_student_password(
    id: int,
    body: StudentResetPasswordRequest,
    request: Request,
    db: Session = Depends(get_db),
    admin: Admin = Depends(require_admin),
):
    student = db.get(Student, id)
    if not student:
        raise HTTPException(status_code=404, detail="Student not found.")

    new_password = body.new_password or generate_secure_password(10)
    student.password_hash = hash_password(new_password)

    log_activity(
        db,
        actor_role="admin",
        actor_id=admin.id,
        actor_label=admin.username,
        action="student_password_reset",
        entity_type="student",
        entity_id=student.id,
        details=f"Reset password for {student.student_id}",
        ip_address=get_client_ip(request),
    )
    db.commit()

    return {
        "message": "Password reset successfully.",
        "credentials": {
            "student_id": student.student_id,
            "new_password": new_password,
        },
    }


@router.patch("/{id}/toggle-active")
def toggle_student_active(
    id: int,
    request: Request,
    db: Session = Depends(get_db),
    admin: Admin = Depends(require_admin),
):
    student = db.get(Student, id)
    if not student:
        raise HTTPException(status_code=404, detail="Student not found.")
    student.is_active = not student.is_active
    log_activity(
        db,
        actor_role="admin",
        actor_id=admin.id,
        actor_label=admin.username,
        action="student_status_changed",
        entity_type="student",
        entity_id=student.id,
        details=f"{student.student_id} set active={student.is_active}",
        ip_address=get_client_ip(request),
    )
    db.commit()
    return {"id": student.id, "student_id": student.student_id, "is_active": student.is_active}


@router.delete("/{id}")
def delete_student(
    id: int,
    request: Request,
    db: Session = Depends(get_db),
    admin: Admin = Depends(require_admin),
):
    student = db.get(Student, id)
    if not student:
        raise HTTPException(status_code=404, detail="Student not found.")
    code = student.student_id
    db.delete(student)
    log_activity(
        db,
        actor_role="admin",
        actor_id=admin.id,
        actor_label=admin.username,
        action="student_deleted",
        entity_type="student",
        entity_id=id,
        details=f"Deleted student {code}",
        ip_address=get_client_ip(request),
    )
    db.commit()
    return {"message": f"Student '{code}' deleted successfully."}


@router.post("/import")
async def import_students(
    request: Request,
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
    admin: Admin = Depends(require_admin),
):
    content = await file.read()
    if not content:
        raise HTTPException(status_code=400, detail="Uploaded file is empty.")
    if len(content) > 5 * 1024 * 1024:
        raise HTTPException(status_code=400, detail="File too large (max 5 MB).")

    rows = parse_tabular_upload(file.filename or "students.csv", content)
    if not rows:
        raise HTTPException(status_code=400, detail="No valid rows found in file.")

    created_credentials = []
    skipped = []
    existing_sids = {r[0] for r in db.query(Student.student_id).all()}
    existing_regs = {r[0] for r in db.query(Student.register_number).all()}

    for idx, row in enumerate(rows, start=2):
        full_name = row.get("full_name") or row.get("name") or ""
        reg_no = row.get("register_number") or row.get("reg_no") or row.get("register_no") or ""
        dept = row.get("department") or row.get("dept") or "General"
        year = row.get("year") or "1"
        section = row.get("section") or row.get("sec") or "A"
        email = row.get("email") or None
        sid = row.get("student_id") or row.get("username") or ""
        plain_pw = row.get("password") or ""

        if not full_name or not reg_no:
            skipped.append({"row": idx, "reason": "Missing full_name or register_number"})
            continue
        if reg_no in existing_regs:
            skipped.append({"row": idx, "reason": f"Duplicate register_number '{reg_no}'"})
            continue

        if not sid:
            sid = generate_unique_student_id(db, department=dept, year=year)
            while sid in existing_sids:
                sid = sid + "X"
        if sid in existing_sids:
            skipped.append({"row": idx, "reason": f"Duplicate student_id '{sid}'"})
            continue

        if not plain_pw or len(plain_pw) < 6:
            plain_pw = generate_secure_password(10)

        student = Student(
            student_id=sid,
            full_name=full_name,
            register_number=reg_no,
            email=email,
            department=dept,
            year=year,
            section=section,
            password_hash=hash_password(plain_pw),
            is_active=True,
            created_by_admin_id=admin.id,
        )
        db.add(student)
        existing_sids.add(sid)
        existing_regs.add(reg_no)
        created_credentials.append(
            {
                "student_id": sid,
                "full_name": full_name,
                "register_number": reg_no,
                "department": dept,
                "year": year,
                "section": section,
                "initial_password": plain_pw,
            }
        )

    log_activity(
        db,
        actor_role="admin",
        actor_id=admin.id,
        actor_label=admin.username,
        action="students_bulk_imported",
        details=f"Imported {len(created_credentials)} students, skipped {len(skipped)}",
        ip_address=get_client_ip(request),
    )
    db.commit()

    return {
        "imported_count": len(created_credentials),
        "skipped_count": len(skipped),
        "created_credentials": created_credentials,
        "skipped": skipped,
    }


@router.get("/export")
def export_students_excel(
    department: Optional[str] = Query(default=None),
    year: Optional[str] = Query(default=None),
    section: Optional[str] = Query(default=None),
    db: Session = Depends(get_db),
    admin: Admin = Depends(require_admin),
):
    q = db.query(Student)
    if department:
        q = q.filter(Student.department == department)
    if year:
        q = q.filter(Student.year == year)
    if section:
        q = q.filter(Student.section == section)
    students = q.order_by(Student.department, Student.year, Student.section, Student.student_id).all()

    headers = ["Student ID", "Full Name", "Register Number", "Email", "Department", "Year", "Section", "Status", "Last Login"]
    rows = [
        [
            s.student_id,
            s.full_name,
            s.register_number,
            s.email or "",
            s.department,
            s.year,
            s.section,
            "Active" if s.is_active else "Inactive",
            s.last_login_at.strftime("%Y-%m-%d %H:%M") if s.last_login_at else "Never",
        ]
        for s in students
    ]
    data = build_excel_bytes("Students", headers, rows)
    return Response(
        content=data,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": 'attachment; filename="students_export.xlsx"'},
    )
