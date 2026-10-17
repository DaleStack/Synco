from fastapi import APIRouter, Request, Form, Depends, HTTPException, status
from fastapi.templating import Jinja2Templates
from fastapi.responses import RedirectResponse
from sqlalchemy.orm import Session
import csv
import io
from fastapi import UploadFile, File
from fastapi.responses import StreamingResponse

from pydantic import BaseModel
from core.agent import process_chat_message
from core.database import get_db
from core.models import ChatMessage, ChatSession, User, Member
from core.security import verify_password, get_current_staff, get_current_admin
from datetime import datetime, timedelta, timezone
from core.models import Transaction, MemberStatus
from core.mcp_tools import TIER_MAP
from sqlalchemy import func

router = APIRouter()
templates = Jinja2Templates(directory="templates")

class ChatRequest(BaseModel):
    message: str
    session_id: int | None = None

class MemberCreate(BaseModel):
    name: str
    tier: str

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
    
    # 1. Date Boundaries
    now = datetime.now(timezone.utc)
    today_start = now.replace(hour=0, minute=0, second=0, microsecond=0)
    yesterday_start = today_start - timedelta(days=1)
    
    # 2. Revenue Calculations
    today_rev = db.query(func.sum(Transaction.amount)).filter(Transaction.transaction_date >= today_start).scalar() or 0.0
    yesterday_rev = db.query(func.sum(Transaction.amount)).filter(
        Transaction.transaction_date >= yesterday_start,
        Transaction.transaction_date < today_start
    ).scalar() or 0.0
    
    growth = 0.0
    if yesterday_rev > 0:
        growth = ((today_rev - yesterday_rev) / yesterday_rev) * 100
    elif today_rev > 0:
        growth = 100.0

    # 3. Daily Transactions (Proxy for activity since check-ins aren't logged in a table yet)
    today_transactions = db.query(Transaction).filter(Transaction.transaction_date >= today_start).count()
    
    # 4. Membership Metrics
    active_count = db.query(Member).filter(Member.status == MemberStatus.active).count()
    next_week = today_start + timedelta(days=7)
    expiring_count = db.query(Member).filter(
        Member.status == MemberStatus.active,
        Member.subscription_end_date >= today_start,
        Member.subscription_end_date <= next_week
    ).count()
    
    expired_members = db.query(Member).filter(
        Member.status == MemberStatus.expired
    ).order_by(Member.subscription_end_date.desc()).limit(6).all()

    # 5. 7-Day Revenue Trend Array
    trend_data = []
    max_rev = 0
    raw_trend = []
    for i in range(6, -1, -1):
        day_start = today_start - timedelta(days=i)
        day_end = day_start + timedelta(days=1)
        day_rev = db.query(func.sum(Transaction.amount)).filter(
            Transaction.transaction_date >= day_start,
            Transaction.transaction_date < day_end
        ).scalar() or 0.0
        
        raw_trend.append({"day": day_start.strftime("%a"), "rev": day_rev})
        if day_rev > max_rev:
            max_rev = day_rev

    for item in raw_trend:
        # Calculate percentage height for CSS, minimum 2% to keep the bar visible
        height = (item["rev"] / max_rev * 100) if max_rev > 0 else 2
        trend_data.append({"day": item["day"], "height": max(height, 2), "amount": item["rev"]})

    return templates.TemplateResponse(
        request=request, 
        name="dashboard.html", 
        context={
            "user": current_user, 
            "sessions": sessions,
            "today_rev": today_rev,
            "growth": growth,
            "today_transactions": today_transactions,
            "active_count": active_count,
            "expiring_count": expiring_count,
            "trend_data": trend_data,
            "expired_members": expired_members
        }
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

@router.post("/api/members")
def create_member_manual(
    payload: MemberCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_staff)
):
    """Manually registers a new member from the UI modal."""
    tier_key = payload.tier.lower()
    if tier_key not in TIER_MAP:
        raise HTTPException(status_code=400, detail="Invalid subscription tier.")
        
    existing = db.query(Member).filter(Member.name.ilike(payload.name)).first()
    if existing:
        raise HTTPException(status_code=400, detail=f"Member '{payload.name}' already exists.")
        
    tier_data = TIER_MAP[tier_key]
    end_date = datetime.now(timezone.utc) + timedelta(days=tier_data["days"])
    
    new_member = Member(
        name=payload.name,
        status=MemberStatus.active,
        subscription_end_date=end_date
    )
    db.add(new_member)
    db.flush() # Flush to get the new member's ID
    
    transaction = Transaction(
        member_id=new_member.id,
        tier_purchased=tier_key,
        amount=tier_data["price"],
        description=f"Manual registration: {tier_key}"
    )
    db.add(transaction)
    db.commit()
    
    return {"status": "success", "message": "Member registered successfully."}

@router.delete("/api/members/{member_id}")
def delete_member(
    member_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_staff)
):
    """Deletes a member and their transaction history."""
    member = db.query(Member).filter(Member.id == member_id).first()
    if not member:
        raise HTTPException(status_code=404, detail="Member not found.")
        
    # Delete transactions first to satisfy SQLite foreign key constraints
    db.query(Transaction).filter(Transaction.member_id == member.id).delete()
    
    # Delete the member
    db.delete(member)
    db.commit()
    
    return {"status": "success", "message": "Member deleted."}

@router.get("/api/members/export")
def export_members_csv(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_staff)
):
    """Generates and downloads a CSV file of all members."""
    members = db.query(Member).all()
    
    # Create an in-memory string buffer for the CSV data
    stream = io.StringIO()
    writer = csv.writer(stream)
    writer.writerow(["ID", "Name", "Status", "Expiration Date", "Latest Tier"])
    
    for m in members:
        tier = m.transactions[-1].tier_purchased.value if m.transactions else 'Unknown'
        exp_date = m.subscription_end_date.strftime('%Y-%m-%d') if m.subscription_end_date else 'N/A'
        writer.writerow([m.id, m.name, m.status.value, exp_date, tier])
    
    response = StreamingResponse(iter([stream.getvalue()]), media_type="text/csv")
    response.headers["Content-Disposition"] = "attachment; filename=synco_members.csv"
    return response

@router.post("/api/members/import")
async def import_members_csv(
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_staff)
):
    """Placeholder for importing members via CSV."""
    if not file.filename.endswith('.csv'):
        raise HTTPException(status_code=400, detail="Only .csv files are supported.")
        
    # In a full implementation, you would read `file.file.read()`, decode it,
    # parse the rows using the `csv` module, and insert them into the DB.
    # For now, we return a success response so the UI toast works.
    
    return {"status": "success", "message": "File received for processing."}