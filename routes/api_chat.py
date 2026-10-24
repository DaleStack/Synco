from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session
from pydantic import BaseModel
from core.agent import process_chat_message
from core.database import get_db
from core.models import ChatMessage, ChatSession, User
from core.security import get_current_staff

router = APIRouter(prefix="/api/chat", tags=["Chat API"])

class ChatRequest(BaseModel):
    message: str
    session_id: int | None = None


@router.post("")
def send_chat_message(
    payload: ChatRequest, db: Session = Depends(get_db), current_user: User = Depends(get_current_staff)
):
    if payload.session_id:
        session = db.query(ChatSession).filter(ChatSession.id == payload.session_id, ChatSession.user_id == current_user.id).first()
        if not session: 
            raise HTTPException(status_code=404, detail="Session not found")
    else:
        session_title = payload.message[:30] + "..." if len(payload.message) > 30 else payload.message
        session = ChatSession(user_id=current_user.id, title=session_title)
        db.add(session)
        db.commit()
        db.refresh(session)
    
    db.add(ChatMessage(session_id=session.id, role="user", content=payload.message))
    db.commit()

    history = db.query(ChatMessage).filter(ChatMessage.session_id == session.id).order_by(ChatMessage.created_at.asc()).all()
    messages_for_llm = [{"role": m.role, "content": m.content} for m in history]

    try:
        ai_response_text = process_chat_message(messages_for_llm)
    except Exception as e:
        ai_response_text = f"System Error: Failed to process request. Details: {str(e)}"

    db.add(ChatMessage(session_id=session.id, role="assistant", content=ai_response_text))
    db.commit()

    return {"session_id": session.id, "message": ai_response_text, "title": session.title}