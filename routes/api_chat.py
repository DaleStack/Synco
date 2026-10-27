import json
import re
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
        # Initialize as New Chat so the UI doesn't flicker
        session_title = "New Chat"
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

    # --- CARD INTERCEPTION PARSER ---
    card_data = None
    
    # Look for anything between <card> and </card>
    card_match = re.search(r'<card>\s*({.*?})\s*</card>', ai_response_text, re.DOTALL)
    if card_match:
        try:
            # Parse the JSON found inside the tags
            card_data = json.loads(card_match.group(1).strip())
            # Strip the ugly <card> block out of the text so the user never sees it in their history
            ai_response_text = re.sub(r'<card>.*?</card>', '', ai_response_text, flags=re.DOTALL).strip()
        except Exception as e:
            print(f"[Parser Error] Failed to decode card JSON: {e}")

    # Generate a dynamic title if this is the first real message
    if session.title == "New Chat" and len(history) <= 1:
        session.title = payload.message[:25] + "..." if len(payload.message) > 25 else payload.message
        db.commit()

    # Save ONLY the cleaned conversational text to the database history
    db.add(ChatMessage(session_id=session.id, role="assistant", content=ai_response_text))
    db.commit()

    return {
        "session_id": session.id, 
        "message": ai_response_text, 
        "title": session.title,
        "card_data": card_data  # Feed the UI renderer
    }