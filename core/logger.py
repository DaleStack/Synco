from sqlalchemy.orm import Session
from core.models import ActivityLog


def log_activity(db: Session, user_id: int, action: str, target: str, description: str):
    """
    Inserts a standardized activity log into the database.
    """
    try:
        new_log = ActivityLog(
            user_id=user_id,
            action=action.upper(),
            target=target,
            description=description,
        )
        db.add(new_log)
        db.commit()
    except Exception as e:
        db.rollback()
        print(f"Failed to write activity log: {e}")
