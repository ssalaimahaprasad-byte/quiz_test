"""Utilities for generating unique Student IDs and secure initial passwords."""
import re
import secrets
import string

from sqlalchemy.orm import Session

from app.models import Student


def generate_secure_password(length: int = 10) -> str:
    """Generate a readable, strong initial password (no ambiguous characters)."""
    upper = "ABCDEFGHJKLMNPQRSTUVWXYZ"
    lower = "abcdefghijkmnopqrstuvwxyz"
    digits = "23456789"
    special = "@#$%&*"
    alphabet = upper + lower + digits
    chars = [
        secrets.choice(upper),
        secrets.choice(lower),
        secrets.choice(digits),
        secrets.choice(special),
    ]
    chars.extend(secrets.choice(alphabet) for _ in range(max(0, length - 4)))
    secrets.SystemRandom().shuffle(chars)
    return "".join(chars)


def generate_unique_student_id(db: Session, department: str = "STU", year: str = "") -> str:
    """Generate a unique Student ID like STU-CS-2026-0001."""
    dept_clean = re.sub(r"[^A-Za-z0-9]", "", (department or "STU").upper())[:4] or "STU"
    year_clean = re.sub(r"[^0-9]", "", str(year or ""))[:4]
    prefix = f"STU-{dept_clean}" + (f"-{year_clean}" if year_clean else "")

    existing_ids = {
        row[0]
        for row in db.query(Student.student_id)
        .filter(Student.student_id.like(f"{prefix}-%"))
        .all()
    }
    seq = 1
    while True:
        candidate = f"{prefix}-{seq:04d}"
        if candidate not in existing_ids:
            return candidate
        seq += 1
