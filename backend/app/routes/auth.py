"""Authentication routes: Separate Admin & Student login portals.

IMPORTANT: There is intentionally NO student self-registration / sign-up endpoint.
Only admins can create student accounts.
"""
from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy.orm import Session

from app.auth.dependencies import (
    get_client_ip,
    get_current_payload,
    require_admin,
    require_student,
)
from app.auth.rate_limiter import login_rate_limiter
from app.auth.security import create_access_token, verify_password
from app.database import get_db
from app.models import Admin, Student
from app.models.entities import utcnow
from app.schemas import (
    AdminLoginRequest,
    StudentLoginRequest,
    TokenResponse,
    UnifiedLoginRequest,
)
from app.services.activity_service import log_activity

router = APIRouter(prefix="/api/auth", tags=["Authentication"])

REMEMBER_ME_EXPIRE_MINUTES = 60 * 24 * 7  # 7 days


@router.post("/login", response_model=TokenResponse)
def unified_login(
    body: UnifiedLoginRequest,
    request: Request,
    db: Session = Depends(get_db),
):
    """Single common login endpoint for both Admins and Students.

    Verifies credentials strictly on the backend and detects the role
    exclusively from the database (never trusts any client-supplied role).
    """
    client_ip = get_client_ip(request)
    identifier = body.identifier.strip()
    login_rate_limiter.enforce("portal", client_ip, identifier)

    expires = REMEMBER_ME_EXPIRE_MINUTES if body.remember_me else None

    # 1. Check Admin accounts first
    admin = db.query(Admin).filter(Admin.username == identifier).first()
    if admin and verify_password(body.password, admin.password_hash):
        if not admin.is_active:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="This administrator account has been deactivated.",
            )
        login_rate_limiter.clear_success("portal", client_ip, identifier)
        admin.last_login_at = utcnow()
        log_activity(
            db,
            actor_role="admin",
            actor_id=admin.id,
            actor_label=admin.username,
            action="admin_login",
            ip_address=client_ip,
        )
        db.commit()

        token = create_access_token(
            subject=str(admin.id),
            role="admin",
            extra_claims={"username": admin.username},
            expires_minutes=expires,
        )
        return TokenResponse(
            access_token=token,
            role="admin",
            user={
                "id": admin.id,
                "username": admin.username,
                "full_name": admin.full_name,
                "email": admin.email,
            },
        )

    # 2. Check Student accounts (Admin-created only)
    student = db.query(Student).filter(Student.student_id == identifier).first()
    if student and verify_password(body.password, student.password_hash):
        if not student.is_active:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Your student account has been deactivated. Please contact your administrator.",
            )
        login_rate_limiter.clear_success("portal", client_ip, identifier)
        student.last_login_at = utcnow()
        log_activity(
            db,
            actor_role="student",
            actor_id=student.id,
            actor_label=student.student_id,
            action="student_login",
            ip_address=client_ip,
        )
        db.commit()

        token = create_access_token(
            subject=str(student.id),
            role="student",
            extra_claims={"student_id": student.student_id},
            expires_minutes=expires,
        )
        return TokenResponse(
            access_token=token,
            role="student",
            user={
                "id": student.id,
                "student_id": student.student_id,
                "full_name": student.full_name,
                "register_number": student.register_number,
                "department": student.department,
                "year": student.year,
                "section": student.section,
                "email": student.email,
            },
        )

    # 3. Neither matched — generic error to avoid user enumeration
    log_activity(
        db,
        actor_role="system",
        actor_id=None,
        actor_label=identifier,
        action="login_failed",
        ip_address=client_ip,
        commit=True,
    )
    raise HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Invalid User ID / Username or password.",
    )


@router.post("/admin/login", response_model=TokenResponse)
def admin_login(
    body: AdminLoginRequest,
    request: Request,
    db: Session = Depends(get_db),
):
    client_ip = get_client_ip(request)
    username = body.username.strip()
    login_rate_limiter.enforce("admin", client_ip, username)

    admin = db.query(Admin).filter(Admin.username == username).first()
    if not admin or not admin.is_active or not verify_password(body.password, admin.password_hash):
        log_activity(
            db,
            actor_role="admin",
            actor_id=admin.id if admin else None,
            actor_label=username,
            action="admin_login_failed",
            ip_address=client_ip,
            commit=True,
        )
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid admin username or password.",
        )

    login_rate_limiter.clear_success("admin", client_ip, username)
    admin.last_login_at = utcnow()
    log_activity(
        db,
        actor_role="admin",
        actor_id=admin.id,
        actor_label=admin.username,
        action="admin_login",
        ip_address=client_ip,
    )
    db.commit()

    token = create_access_token(
        subject=str(admin.id),
        role="admin",
        extra_claims={"username": admin.username},
    )
    return TokenResponse(
        access_token=token,
        role="admin",
        user={
            "id": admin.id,
            "username": admin.username,
            "full_name": admin.full_name,
            "email": admin.email,
        },
    )


@router.post("/student/login", response_model=TokenResponse)
def student_login(
    body: StudentLoginRequest,
    request: Request,
    db: Session = Depends(get_db),
):
    client_ip = get_client_ip(request)
    student_code = body.student_id.strip()
    login_rate_limiter.enforce("student", client_ip, student_code)

    student = db.query(Student).filter(Student.student_id == student_code).first()
    if not student or not verify_password(body.password, student.password_hash):
        log_activity(
            db,
            actor_role="student",
            actor_id=student.id if student else None,
            actor_label=student_code,
            action="student_login_failed",
            ip_address=client_ip,
            commit=True,
        )
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid Student ID or password.",
        )

    if not student.is_active:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Your student account has been deactivated. Please contact your administrator.",
        )

    login_rate_limiter.clear_success("student", client_ip, student_code)
    student.last_login_at = utcnow()
    log_activity(
        db,
        actor_role="student",
        actor_id=student.id,
        actor_label=student.student_id,
        action="student_login",
        ip_address=client_ip,
    )
    db.commit()

    token = create_access_token(
        subject=str(student.id),
        role="student",
        extra_claims={"student_id": student.student_id},
    )
    return TokenResponse(
        access_token=token,
        role="student",
        user={
            "id": student.id,
            "student_id": student.student_id,
            "full_name": student.full_name,
            "register_number": student.register_number,
            "department": student.department,
            "year": student.year,
            "section": student.section,
            "email": student.email,
        },
    )


@router.get("/admin/me")
def admin_me(admin: Admin = Depends(require_admin)):
    return {
        "role": "admin",
        "id": admin.id,
        "username": admin.username,
        "full_name": admin.full_name,
        "email": admin.email,
        "last_login_at": admin.last_login_at,
    }


@router.get("/student/me")
def student_me(student: Student = Depends(require_student)):
    return {
        "role": "student",
        "id": student.id,
        "student_id": student.student_id,
        "full_name": student.full_name,
        "register_number": student.register_number,
        "department": student.department,
        "year": student.year,
        "section": student.section,
        "email": student.email,
        "last_login_at": student.last_login_at,
    }


@router.post("/logout")
def logout(payload: dict = Depends(get_current_payload)):
    # Stateless JWT logout: client discards token. Included for audit clarity.
    return {"message": "Logged out successfully."}
