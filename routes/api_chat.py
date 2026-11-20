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
    payload: ChatRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_staff),
):
    if payload.session_id:
        session = (
            db.query(ChatSession)
            .filter(
                ChatSession.id == payload.session_id,
                ChatSession.user_id == current_user.id,
            )
            .first()
        )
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

    history = (
        db.query(ChatMessage)
        .filter(ChatMessage.session_id == session.id)
        .order_by(ChatMessage.created_at.asc())
        .all()
    )
    messages_for_llm = [{"role": m.role, "content": m.content} for m in history]

    try:
        ai_response_text = process_chat_message(
            messages_for_llm, user_role=current_user.role.value
        )
    except Exception as e:
        ai_response_text = f"System Error: Failed to process request. Details: {str(e)}"

    # Generate a dynamic title if this is the first real message
    if session.title == "New Chat" and len(history) <= 1:
        session.title = (
            payload.message[:25] + "..."
            if len(payload.message) > 25
            else payload.message
        )

    # 1. SAVE RAW TEXT TO DB FIRST (So the <card> JSON persists for future page reloads)
    db.add(
        ChatMessage(session_id=session.id, role="assistant", content=ai_response_text)
    )
    db.commit()

    # 2. PARSE AND STRIP ONLY FOR THE IMMEDIATE JSON RESPONSE
    extracted_cards = []

    # Use finditer to grab EVERY card block in the response
    for match in re.finditer(
        r"<card>\s*(.*?)\s*</card>", ai_response_text, re.DOTALL | re.IGNORECASE
    ):
        try:
            # Clean accidental markdown blockticks if the AI disobeys the system prompt
            clean_json = (
                match.group(1).replace("```json", "").replace("```", "").strip()
            )
            extracted_cards.append(json.loads(clean_json))
        except Exception as e:
            print(f"[Parser Error] Failed to decode card JSON: {e}")

    # Strip all card tags from the conversational text so the UI doesn't display raw JSON
    clean_response_text = re.sub(
        r"<card>.*?</card>", "", ai_response_text, flags=re.DOTALL | re.IGNORECASE
    ).strip()

    return {
        "session_id": session.id,
        "message": clean_response_text,
        "title": session.title,
        "card_data": extracted_cards,  # Now returning the full array of parsed dictionaries
    }


class SessionRenameRequest(BaseModel):
    title: str


@router.patch("/sessions/{session_id}/pin")
def toggle_pin_session(
    session_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_staff),
):
    session = (
        db.query(ChatSession)
        .filter(ChatSession.id == session_id, ChatSession.user_id == current_user.id)
        .first()
    )
    if not session:
        raise HTTPException(status_code=404, detail="Session not found")

    session.is_pinned = not bool(session.is_pinned)
    db.commit()
    return {"status": "success", "is_pinned": session.is_pinned}


@router.patch("/sessions/{session_id}/rename")
def rename_session(
    session_id: int,
    payload: SessionRenameRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_staff),
):
    clean_title = payload.title.strip()
    if not clean_title:
        raise HTTPException(status_code=400, detail="Title cannot be empty")

    session = (
        db.query(ChatSession)
        .filter(ChatSession.id == session_id, ChatSession.user_id == current_user.id)
        .first()
    )
    if not session:
        raise HTTPException(status_code=404, detail="Session not found")

    session.title = clean_title[:100]
    db.commit()
    return {"status": "success", "title": session.title}


@router.delete("/sessions/{session_id}")
def delete_session(
    session_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_staff),
):
    session = (
        db.query(ChatSession)
        .filter(ChatSession.id == session_id, ChatSession.user_id == current_user.id)
        .first()
    )
    if not session:
        raise HTTPException(status_code=404, detail="Session not found")

    db.delete(session)
    db.commit()
    return {"status": "success"}
