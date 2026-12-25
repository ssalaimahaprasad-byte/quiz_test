"""Activity logging service."""
from typing import Optional

from sqlalchemy.orm import Session

from app.models import ActivityLog


def log_activity(
    db: Session,
    *,
    actor_role: str,
    actor_id: Optional[int],
    actor_label: str,
    action: str,
    entity_type: Optional[str] = None,
    entity_id: Optional[int] = None,
    details: Optional[str] = None,
    ip_address: Optional[str] = None,
    commit: bool = False,
) -> ActivityLog:
    entry = ActivityLog(
        actor_role=actor_role,
        actor_id=actor_id,
        actor_label=actor_label[:120],
        action=action[:120],
        entity_type=entity_type,
        entity_id=entity_id,
        details=details,
        ip_address=ip_address,
    )
    db.add(entry)
    if commit:
        db.commit()
    return entry
