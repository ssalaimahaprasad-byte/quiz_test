"""Admin Settings endpoints."""
from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy.orm import Session

from app.auth.dependencies import get_client_ip, require_admin
from app.auth.security import hash_password, verify_password
from app.config import get_settings
from app.database import get_db
from app.models import Admin, AppSetting
from app.schemas import SettingsUpdate
from app.services.activity_service import log_activity

router = APIRouter(prefix="/api/admin/settings", tags=["Settings"])

DEFAULT_SETTINGS = {
    "institution_name": "Smart AI Quiz Portal",
    "default_quiz_instructions": "Read each question carefully. Your individual timer starts when you click Start Quiz and cannot be paused or extended. Answers are saved automatically.",
    "default_pass_percentage": "40",
    "default_allow_review": "true",
    "ai_default_language": "English",
}


@router.get("")
def get_app_settings(
    db: Session = Depends(get_db),
    admin: Admin = Depends(require_admin),
):
    rows = db.query(AppSetting).all()
    values = dict(DEFAULT_SETTINGS)
    for r in rows:
        values[r.setting_key] = r.setting_value

    cfg = get_settings()
    return {
        "settings": values,
        "system_info": {
            "database_backend": "MySQL (Aiven Cloud)" if cfg.is_mysql else "SQLite (Local Development)",
            "redis_enabled": cfg.REDIS_ENABLED,
            "ai_gemini_configured": bool(cfg.GEMINI_API_KEY),
            "ai_openai_configured": bool(cfg.OPENAI_API_KEY),
            "ai_demo_fallback": cfg.AI_ALLOW_DEMO_FALLBACK,
            "pool_size": cfg.DB_POOL_SIZE if cfg.is_mysql else "N/A (SQLite)",
        },
    }


@router.put("")
def update_app_settings(
    body: SettingsUpdate,
    request: Request,
    db: Session = Depends(get_db),
    admin: Admin = Depends(require_admin),
):
    updates = {
        "institution_name": body.institution_name,
        "default_quiz_instructions": body.default_quiz_instructions,
        "default_pass_percentage": body.default_pass_percentage,
        "default_allow_review": body.default_allow_review,
        "ai_default_language": body.ai_default_language,
    }
    for key, val in updates.items():
        if val is None:
            continue
        row = db.query(AppSetting).filter(AppSetting.setting_key == key).first()
        if row:
            row.setting_value = str(val).strip()
        else:
            db.add(AppSetting(setting_key=key, setting_value=str(val).strip()))

    pw_changed = False
    if body.change_admin_password_new:
        if not body.change_admin_password_current:
            raise HTTPException(status_code=400, detail="Current password is required to set a new password.")
        if not verify_password(body.change_admin_password_current, admin.password_hash):
            raise HTTPException(status_code=400, detail="Current admin password is incorrect.")
        if len(body.change_admin_password_new) < 8:
            raise HTTPException(status_code=400, detail="New admin password must be at least 8 characters.")
        admin.password_hash = hash_password(body.change_admin_password_new)
        pw_changed = True

    log_activity(
        db,
        actor_role="admin",
        actor_id=admin.id,
        actor_label=admin.username,
        action="settings_updated",
        details="Admin password changed" if pw_changed else "Updated portal settings",
        ip_address=get_client_ip(request),
    )
    db.commit()
    return {"message": "Settings saved successfully.", "password_changed": pw_changed}
