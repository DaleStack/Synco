from fastapi import APIRouter, Request, Form, Depends, HTTPException, status
from fastapi.templating import Jinja2Templates
from fastapi.responses import RedirectResponse
from sqlalchemy.orm import Session

from pydantic import BaseModel
from core.agent import process_chat_message
from core.database import get_db
from core.models import ChatMessage, ChatSession, User, Member
from core.security import verify_password, get_current_staff, get_current_admin

router = APIRouter()
templates = Jinja2Templates(directory="templates")

class ChatRequest(BaseModel):
    message: str
    session_id: int | None = None

# --- Public & Landing Routes ---

@router.get("/")
async def landing_page(request: Request):
    """Public landing page for Synco."""
    return {"message": "Welcome to Synco Gym Management. Go to /login to access the system."}

# --- Authentication Routes ---

@router.get("/login")
async def login_page(request: Request):
    # If already logged in, redirect directly to their dashboard/workspace
    if request.session.get("user_id"):
        if request.session.get("role") == "admin":
            return RedirectResponse(url="/admin/dashboard", status_code=303)
        return RedirectResponse(url="/chat", status_code=303)
        
    return templates.TemplateResponse(
        request=request,
        name="login.html",
        context={}
    )

@router.post("/login")
async def process_login(
    request: Request,
    username: str = Form(...),
    password: str = Form(...),
    db: Session = Depends(get_db)
):
    user = db.query(User).filter(User.username == username).first()
    
    if not user or not verify_password(password, user.password_hash):
        return templates.TemplateResponse(
            request=request, 
            name="login.html", 
            context={"error": "Invalid username or password"}
        )
    
    request.session["user_id"] = user.id
    request.session["role"] = user.role.value
    
    # Admin goes to dashboard, Staff goes to chat
    if user.role.value == "admin":
        return RedirectResponse(url="/admin/dashboard", status_code=303)
    return RedirectResponse(url="/chat", status_code=303)

@router.get("/logout")
async def logout(request: Request):
    request.session.clear()
    return RedirectResponse(url="/login", status_code=303)

# --- Secured UI Routes ---
    
@router.get("/chat")
async def staff_chat_interface(
    request: Request, 
    session_id: int | None = None,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_staff)
):
    # 1. Fetch all sessions for the sidebar folder
    sessions = db.query(ChatSession).filter(
        ChatSession.user_id == current_user.id
    ).order_by(ChatSession.created_at.desc()).all()
    
    # 2. Fetch history if clicking a specific past session
    messages = []
    current_session = None
    if session_id:
        current_session = db.query(ChatSession).filter(
            ChatSession.id == session_id, 
            ChatSession.user_id == current_user.id
        ).first()
        if current_session:
            messages = db.query(ChatMessage).filter(
                ChatMessage.session_id == session_id
            ).order_by(ChatMessage.created_at.asc()).all()

    return templates.TemplateResponse(
        request=request, 
        name="chat.html", 
        context={
            "user": current_user, 
            "sessions": sessions,
            "current_session": current_session,
            "messages": messages
        }
    )

@router.get("/members")
async def members_view(
    request: Request, 
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_staff)
):
    sessions = db.query(ChatSession).filter(ChatSession.user_id == current_user.id).order_by(ChatSession.created_at.desc()).all()
    members = db.query(Member).all()
    return templates.TemplateResponse(
        request=request, 
        name="members.html", 
        context={"user": current_user, "sessions": sessions, "members": members}
    )

@router.get("/admin/dashboard")
async def admin_dashboard(
    request: Request, 
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_admin)
):
    sessions = db.query(ChatSession).filter(ChatSession.user_id == current_user.id).order_by(ChatSession.created_at.desc()).all()
    return templates.TemplateResponse(
        request=request, 
        name="dashboard.html", 
        context={"user": current_user, "sessions": sessions}
    )

# --- API Endpoints ---

@router.post("/api/chat")
def send_chat_message(
    payload: ChatRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_staff)
):
    """Processes a chat message, triggers the agent, and saves the history."""
    
    # 1. Resolve the Chat Session
    # 1. Resolve the Chat Session
    if payload.session_id:
        session = db.query(ChatSession).filter(
            ChatSession.id == payload.session_id, 
            ChatSession.user_id == current_user.id
        ).first()
        if not session:
            raise HTTPException(status_code=404, detail="Session not found")
    else:
        # Generate dynamic title from the first 30 characters of the prompt
        session_title = payload.message[:30] + "..." if len(payload.message) > 30 else payload.message
        
        session = ChatSession(
            user_id=current_user.id, 
            title=session_title
        )
        db.add(session)
        db.commit()
        db.refresh(session)
    
    # 2. Save the User's Message
    user_msg = ChatMessage(session_id=session.id, role="user", content=payload.message)
    db.add(user_msg)
    db.commit()

    # 3. Load full history for context
    history = db.query(ChatMessage).filter(
        ChatMessage.session_id == session.id
    ).order_by(ChatMessage.created_at.asc()).all()
    
    messages_for_llm = [{"role": m.role, "content": m.content} for m in history]

    # 4. Trigger the AI Agent
    try:
        # This calls gemma4:31b-cloud, executes FastMCP tools if needed, and returns the final string
        ai_response_text = process_chat_message(messages_for_llm)
    except Exception as e:
        ai_response_text = f"System Error: Failed to process request. Details: {str(e)}"

    # 5. Save the AI's Message
    ai_msg = ChatMessage(session_id=session.id, role="assistant", content=ai_response_text)
    db.add(ai_msg)
    db.commit()

    # 6. Return response to the frontend
    return {
        "session_id": session.id, 
        "message": ai_response_text,
        "title": session.title
    }