from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy.orm import Session
from core.database import get_db
from core.models import User, Member, MemberStatus, ChatMessage
from core.security import get_current_staff
from core.logger import log_activity

router = APIRouter(prefix="/api/admin", tags=["Admin API"])


# Upgraded to accept the decision and the chat session ID
class AdminActionRequest(BaseModel):
    action: str
    target: str
    decision: str = "approve"
    session_id: int | None = None


@router.post("/execute-action")
def execute_admin_action(
    payload: AdminActionRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_staff),
):
    if current_user.role.value != "admin":
        raise HTTPException(
            status_code=403, detail="Unauthorized. Admin clearance strictly required."
        )

    # 1. Handle Approvals (Modify Database Status)
    if payload.decision == "approve":
        member = db.query(Member).filter(Member.name.ilike(payload.target)).first()
        if not member:
            raise HTTPException(
                status_code=404,
                detail=f"Target member '{payload.target}' not found in the database.",
            )

        action_type = payload.action.lower()
        if action_type == "delete":
            member.status = MemberStatus.cancelled
            message = f"Successfully archived member: {member.name}."
        elif action_type == "suspend":
            member.status = MemberStatus.expired
            message = f"Successfully expired member: {member.name}."
        else:
            raise HTTPException(
                status_code=400,
                detail=f"Unknown security action requested: {action_type}",
            )

        log_activity(
            db=db,
            user_id=current_user.id,
            action=action_type.upper(),
            target="Member",
            description=f"Admin explicitly approved {action_type} for '{member.name}'.",
        )
    else:
        # Handle Rejections
        message = "Action rejected."

    # 2. PERSIST CHAT STATE: Rewrite the raw JSON in the database so it survives page refreshes!
    if payload.session_id:
        last_msg = (
            db.query(ChatMessage)
            .filter(
                ChatMessage.session_id == payload.session_id,
                ChatMessage.role == "assistant",
            )
            .order_by(ChatMessage.created_at.desc())
            .first()
        )

        if last_msg:
            # We rewrite the JSON type key natively in the database string
            if payload.decision == "approve":
                last_msg.content = last_msg.content.replace(
                    '"type": "confirmation"', '"type": "confirmation_approved"'
                )
            else:
                last_msg.content = last_msg.content.replace(
                    '"type": "confirmation"', '"type": "confirmation_rejected"'
                )

    db.commit()
    return {"status": "success", "message": message}
