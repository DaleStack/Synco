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
from core.models import ChatMessage, ChatSession, RoleEnum, User, Member, SystemConfig, SubscriptionPlan
from core.schemas import UserCreate, UserUpdate, UserPasswordUpdate, SystemConfigUpdate, SubscriptionPlanCreate, SubscriptionPlanUpdate
from core.security import verify_password, hash_password, get_current_staff, get_current_admin
from datetime import datetime, timedelta, timezone
from core.models import Transaction, MemberStatus
from sqlalchemy import func

router = APIRouter()
templates = Jinja2Templates(directory="templates")

class ChatRequest(BaseModel):
    message: str
    session_id: int | None = None

class MemberCreate(BaseModel):
    name: str
    tier: str

# --- Public & Authentication Routes ---

@router.get("/")
async def landing_page(request: Request):
    return {"message": "Welcome to Synco Gym Management. Go to /login to access the system."}

@router.get("/login")
async def login_page(request: Request):
    if request.session.get("user_id"):
        if request.session.get("role") == "admin":
            return RedirectResponse(url="/admin/dashboard", status_code=303)
        return RedirectResponse(url="/chat", status_code=303)
    return templates.TemplateResponse(request=request, name="login.html", context={})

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
            request=request, name="login.html", context={"error": "Invalid username or password"}
        )
    
    request.session["user_id"] = user.id
    request.session["role"] = user.role.value
    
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
    sessions = db.query(ChatSession).filter(ChatSession.user_id == current_user.id).order_by(ChatSession.created_at.desc()).all()
    messages = []
    current_session = None
    if session_id:
        current_session = db.query(ChatSession).filter(
            ChatSession.id == session_id, ChatSession.user_id == current_user.id
        ).first()
        if current_session:
            messages = db.query(ChatMessage).filter(ChatMessage.session_id == session_id).order_by(ChatMessage.created_at.asc()).all()

    return templates.TemplateResponse(
        request=request, name="chat.html", 
        context={"user": current_user, "sessions": sessions, "current_session": current_session, "messages": messages}
    )

@router.get("/members")
async def members_view(
    request: Request, 
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_staff)
):
    # Notice we no longer fetch db.query(Member).all() here!
    # The UI loads instantly, and JS will fetch the first page via the API.
    sessions = db.query(ChatSession).filter(ChatSession.user_id == current_user.id).order_by(ChatSession.created_at.desc()).all()
    return templates.TemplateResponse(
        request=request, name="members.html", 
        context={"user": current_user, "sessions": sessions}
    )

@router.get("/admin/dashboard")
async def admin_dashboard(
    request: Request, 
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_admin)
):
    sessions = db.query(ChatSession).filter(ChatSession.user_id == current_user.id).order_by(ChatSession.created_at.desc()).all()
    
    now = datetime.now(timezone.utc)
    today_start = now.replace(hour=0, minute=0, second=0, microsecond=0)
    yesterday_start = today_start - timedelta(days=1)
    
    today_rev = db.query(func.sum(Transaction.amount)).filter(Transaction.transaction_date >= today_start).scalar() or 0.0
    yesterday_rev = db.query(func.sum(Transaction.amount)).filter(
        Transaction.transaction_date >= yesterday_start, Transaction.transaction_date < today_start
    ).scalar() or 0.0
    
    growth = ((today_rev - yesterday_rev) / yesterday_rev) * 100 if yesterday_rev > 0 else (100.0 if today_rev > 0 else 0.0)
    today_transactions = db.query(Transaction).filter(Transaction.transaction_date >= today_start).count()
    active_count = db.query(Member).filter(Member.status == MemberStatus.active).count()
    next_week = today_start + timedelta(days=7)
    expiring_count = db.query(Member).filter(
        Member.status == MemberStatus.active, Member.subscription_end_date >= today_start, Member.subscription_end_date <= next_week
    ).count()
    
    expired_members = db.query(Member).filter(Member.status == MemberStatus.expired).order_by(Member.subscription_end_date.desc()).limit(6).all()

    trend_data = []
    max_rev = 0
    raw_trend = []
    for i in range(6, -1, -1):
        day_start = today_start - timedelta(days=i)
        day_end = day_start + timedelta(days=1)
        day_rev = db.query(func.sum(Transaction.amount)).filter(
            Transaction.transaction_date >= day_start, Transaction.transaction_date < day_end
        ).scalar() or 0.0
        
        raw_trend.append({"day": day_start.strftime("%a"), "rev": day_rev})
        if day_rev > max_rev: max_rev = day_rev

    for item in raw_trend:
        height = (item["rev"] / max_rev * 100) if max_rev > 0 else 2
        trend_data.append({"day": item["day"], "height": max(height, 2), "amount": item["rev"]})

    return templates.TemplateResponse(
        request=request, name="dashboard.html", 
        context={
            "user": current_user, "sessions": sessions, "today_rev": today_rev, "growth": growth,
            "today_transactions": today_transactions, "active_count": active_count,
            "expiring_count": expiring_count, "trend_data": trend_data, "expired_members": expired_members
        }
    )

# --- API Endpoints ---

@router.get("/api/members/list")
def api_members_list(
    page: int = 1,
    limit: int = 15,
    search: str = "",
    tab: str = "All",
    status_filter: str = "All",
    tier_filter: str = "All",
    sort_col: str = "name",
    sort_asc: str = "true",
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_staff)
):
    """Server-side filtering, sorting, and pagination for the Members table."""
    query = db.query(Member)

    if search:
        query = query.filter(Member.name.ilike(f"%{search}%"))

    if status_filter != "All":
        status_enum = MemberStatus.active if status_filter == "Active" else MemberStatus.expired
        query = query.filter(Member.status == status_enum)

    all_members = query.all()
    
    # Map necessary data and evaluate Tiers efficiently in Python
    data = []
    for m in all_members:
        # REMOVED .value HERE
        tier = m.transactions[-1].tier_purchased if m.transactions else 'unknown'
        tier_group = 'Daily' if 'daily' in tier.lower() or 'treadmill only' in tier.lower() else 'Subscription'
        
        # 1. Broad Group Filter (Tabs)
        if tab != 'All' and tier_group != tab:
            continue
            
        # 2. Precise Tier Filter (Dropdown)
        if tier_filter != 'All' and tier.lower() != tier_filter.lower():
            continue
            
        data.append({
            "id": m.id,
            "name": m.name,
            "tier": tier,
            "status": m.status.value,
            "date": m.subscription_end_date.isoformat() if m.subscription_end_date else '0000-00-00',
            "date_str": m.subscription_end_date.strftime('%d %b %Y') if m.subscription_end_date else 'N/A'
        })

    # Execute dynamic sort
    is_asc = sort_asc.lower() == "true"
    if sort_col == "name":
        data.sort(key=lambda x: x["name"].lower(), reverse=not is_asc)
    elif sort_col == "date":
        data.sort(key=lambda x: x["date"], reverse=not is_asc)
    elif sort_col == "status":
        data.sort(key=lambda x: x["status"].lower(), reverse=not is_asc)

    # Slice for strict server pagination
    total_items = len(data)
    total_pages = max(1, (total_items + limit - 1) // limit)
    page = min(max(1, page), total_pages)
    
    start_idx = (page - 1) * limit
    paginated_data = data[start_idx : start_idx + limit]

    return {
        "items": paginated_data,
        "total": total_items,
        "page": page,
        "total_pages": total_pages,
        "limit": limit
    }

@router.post("/api/chat")
def send_chat_message(
    payload: ChatRequest, db: Session = Depends(get_db), current_user: User = Depends(get_current_staff)
):
    if payload.session_id:
        session = db.query(ChatSession).filter(ChatSession.id == payload.session_id, ChatSession.user_id == current_user.id).first()
        if not session: raise HTTPException(status_code=404, detail="Session not found")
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

@router.post("/api/members")
def create_member_manual(
    payload: MemberCreate, db: Session = Depends(get_db), current_user: User = Depends(get_current_staff)
):
    # Dynamically fetch the plan from the database instead of the hardcoded TIER_MAP
    plan = db.query(SubscriptionPlan).filter(
        SubscriptionPlan.name.ilike(payload.tier), 
        SubscriptionPlan.is_active == True
    ).first()
    
    if not plan: 
        raise HTTPException(status_code=400, detail="Invalid or inactive subscription plan.")
        
    if db.query(Member).filter(Member.name.ilike(payload.name)).first(): 
        raise HTTPException(status_code=400, detail=f"Member '{payload.name}' already exists.")
        
    end_date = datetime.now(timezone.utc) + timedelta(days=plan.duration_days)
    
    new_member = Member(name=payload.name, status=MemberStatus.active, subscription_end_date=end_date)
    db.add(new_member)
    db.flush()
    
    db.add(Transaction(
        member_id=new_member.id, 
        tier_purchased=plan.name, 
        amount=plan.price, 
        description=f"Manual registration: {plan.name}"
    ))
    db.commit()
    return {"status": "success", "message": "Member registered successfully."}

@router.delete("/api/members/{member_id}")
def delete_member(member_id: int, db: Session = Depends(get_db), current_user: User = Depends(get_current_staff)):
    member = db.query(Member).filter(Member.id == member_id).first()
    if not member: raise HTTPException(status_code=404, detail="Member not found.")
    db.query(Transaction).filter(Transaction.member_id == member.id).delete()
    db.delete(member)
    db.commit()
    return {"status": "success", "message": "Member deleted."}

@router.get("/api/members/export")
def export_members_csv(db: Session = Depends(get_db), current_user: User = Depends(get_current_staff)):
    members = db.query(Member).all()
    stream = io.StringIO()
    writer = csv.writer(stream)
    writer.writerow(["ID", "Name", "Status", "Expiration Date", "Latest Tier"])
    
    for m in members:
        # REMOVED .value HERE
        tier = m.transactions[-1].tier_purchased if m.transactions else 'Unknown'
        exp_date = m.subscription_end_date.strftime('%Y-%m-%d') if m.subscription_end_date else 'N/A'
        writer.writerow([m.id, m.name, m.status.value, exp_date, tier])
    
    response = StreamingResponse(iter([stream.getvalue()]), media_type="text/csv")
    response.headers["Content-Disposition"] = "attachment; filename=synco_members.csv"
    return response

@router.post("/api/members/import")
async def import_members_csv(file: UploadFile = File(...), db: Session = Depends(get_db), current_user: User = Depends(get_current_staff)):
    if not file.filename.endswith('.csv'): raise HTTPException(status_code=400, detail="Only .csv files are supported.")
    return {"status": "success", "message": "File received for processing."}

@router.get("/api/logs")
def get_financial_logs(
    log_type: str = "daily",
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_staff)
):
    """Returns aggregated revenue logs grouped by day or month."""
    # SQLite date formatting
    if log_type == "daily":
        date_expr = func.strftime('%Y-%m-%d', Transaction.transaction_date)
    else:
        date_expr = func.strftime('%Y-%m', Transaction.transaction_date)

    logs = db.query(
        date_expr.label('period'),
        func.count(Transaction.id).label('tx_count'),
        func.sum(Transaction.amount).label('total_revenue')
    ).group_by(date_expr).order_by(date_expr.desc()).all()

    return [{"period": l.period, "tx_count": l.tx_count, "revenue": l.total_revenue or 0} for l in logs]

@router.get("/api/logs/{period}/summary")
def get_log_summary(
    period: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_staff)
):
    """Returns a tier-by-tier breakdown of revenue for a specific period."""
    transactions = db.query(Transaction).filter(
        func.strftime('%Y-%m-%d', Transaction.transaction_date).startswith(period)
    ).all()

    breakdown = {}
    total_revenue = 0

    for t in transactions:
        # REMOVED .value HERE
        tier = t.tier_purchased.title()
        if tier not in breakdown:
            breakdown[tier] = {"count": 0, "revenue": 0}
        
        breakdown[tier]["count"] += 1
        breakdown[tier]["revenue"] += t.amount
        total_revenue += t.amount

    breakdown_list = [
        {"tier": k, "count": v["count"], "revenue": v["revenue"]} 
        for k, v in breakdown.items()
    ]
    breakdown_list.sort(key=lambda x: x["revenue"], reverse=True)

    return {"period": period, "breakdown": breakdown_list, "total_revenue": total_revenue}

# --- Settings & Configuration Routes (NEW) ---

@router.get("/settings/users")
async def settings_users_view(
    request: Request, 
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_admin)
):
    sessions = db.query(ChatSession).filter(ChatSession.user_id == current_user.id).order_by(ChatSession.created_at.desc()).all()
    # Fetch all system users to populate the management table
    all_users = db.query(User).order_by(User.id.asc()).all()
    
    return templates.TemplateResponse(
        request=request, name="settings_users.html", 
        context={"user": current_user, "sessions": sessions, "system_users": all_users}
    )

@router.get("/settings/profile")
async def settings_profile_view(
    request: Request, 
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_staff)
):
    sessions = db.query(ChatSession).filter(ChatSession.user_id == current_user.id).order_by(ChatSession.created_at.desc()).all()
    
    return templates.TemplateResponse(
        request=request, name="settings_profile.html", 
        context={"user": current_user, "sessions": sessions}
    )

# --- User Management API Endpoints ---

@router.get("/api/users/list")
def api_users_list(
    page: int = 1,
    limit: int = 15,
    search: str = "",
    sort_col: str = "id",
    sort_asc: str = "true",
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_admin)
):
    """Server-side filtering, sorting, and pagination for the Users table."""
    query = db.query(User)

    if search:
        query = query.filter(User.username.ilike(f"%{search}%"))

    all_users = query.all()
    
    data = [
        {
            "id": u.id,
            "username": u.username,
            "role": u.role.value
        } for u in all_users
    ]

    # Execute dynamic sort
    is_asc = sort_asc.lower() == "true"
    if sort_col == "username":
        data.sort(key=lambda x: x["username"].lower(), reverse=not is_asc)
    elif sort_col == "role":
        data.sort(key=lambda x: x["role"].lower(), reverse=not is_asc)
    else:
        data.sort(key=lambda x: x["id"], reverse=not is_asc)

    # Slice for strict server pagination
    total_items = len(data)
    total_pages = max(1, (total_items + limit - 1) // limit)
    page = min(max(1, page), total_pages)
    
    start_idx = (page - 1) * limit
    paginated_data = data[start_idx : start_idx + limit]

    return {
        "items": paginated_data,
        "total": total_items,
        "page": page,
        "total_pages": total_pages,
        "limit": limit
    }

@router.post("/api/users")
def create_system_user(
    payload: UserCreate, 
    db: Session = Depends(get_db), 
    current_user: User = Depends(get_current_admin)
):
    """Creates a new staff or admin account."""
    if db.query(User).filter(User.username.ilike(payload.username)).first():
        raise HTTPException(status_code=400, detail=f"Username '{payload.username}' is already taken.")
        
    role_enum = RoleEnum.admin if payload.role.lower() == "admin" else RoleEnum.staff
    
    new_user = User(
        username=payload.username,
        password_hash=hash_password(payload.password),
        role=role_enum
    )
    
    db.add(new_user)
    db.commit()
    return {"status": "success", "message": "Account created successfully."}

@router.put("/api/users/{user_id}")
def update_system_user(
    user_id: int,
    payload: UserUpdate, 
    db: Session = Depends(get_db), 
    current_user: User = Depends(get_current_admin)
):
    """Updates an existing user's username, role, and optionally their password."""
    user = db.query(User).filter(User.id == user_id).first()
    if not user:
        raise HTTPException(status_code=404, detail="User not found.")
        
    # Check for username collision if they are changing their username
    if payload.username.lower() != user.username.lower():
        if db.query(User).filter(User.username.ilike(payload.username)).first():
            raise HTTPException(status_code=400, detail="Username is already taken.")
            
    user.username = payload.username
    user.role = RoleEnum.admin if payload.role.lower() == "admin" else RoleEnum.staff
    
    # Only update the password hash if a new password was typed in the edit form
    if payload.password and payload.password.strip():
        user.password_hash = hash_password(payload.password)
        
    db.commit()
    return {"status": "success", "message": "Account updated."}

@router.delete("/api/users/{user_id}")
def delete_system_user(
    user_id: int, 
    db: Session = Depends(get_db), 
    current_user: User = Depends(get_current_admin)
):
    """Deletes a user account. Prevents an admin from deleting their own account."""
    if user_id == current_user.id:
        raise HTTPException(status_code=400, detail="You cannot delete your own active session account.")
        
    user = db.query(User).filter(User.id == user_id).first()
    if not user:
        raise HTTPException(status_code=404, detail="User not found.")
        
    db.delete(user)
    db.commit()
    return {"status": "success", "message": "Account deleted."}

# --- Profile & System Settings Endpoints ---

@router.put("/api/users/me/password")
def update_own_password(
    payload: UserPasswordUpdate, 
    db: Session = Depends(get_db), 
    current_user: User = Depends(get_current_staff)
):
    """Allows a logged-in user to change their own password."""
    if not verify_password(payload.current_password, current_user.password_hash):
        raise HTTPException(status_code=400, detail="Incorrect current password.")
        
    current_user.password_hash = hash_password(payload.new_password)
    db.commit()
    return {"status": "success", "message": "Password updated successfully."}

@router.get("/api/system/config")
def get_system_config(
    db: Session = Depends(get_db), 
    current_user: User = Depends(get_current_admin)
):
    """Retrieves all global system configurations as a key-value dictionary."""
    configs = db.query(SystemConfig).all()
    return {c.key: c.value for c in configs}

@router.put("/api/system/config")
def update_system_config(
    payload: SystemConfigUpdate, 
    db: Session = Depends(get_db), 
    current_user: User = Depends(get_current_admin)
):
    """Upserts global system configurations."""
    for item in payload.configs:
        config = db.query(SystemConfig).filter(SystemConfig.key == item.key).first()
        if config:
            config.value = item.value
        else:
            new_config = SystemConfig(key=item.key, value=item.value)
            db.add(new_config)
            
    db.commit()
    return {"status": "success", "message": "System configuration updated."}

# --- Subscription Management Routes (NEW) ---

@router.get("/settings/subscriptions")
async def settings_subscriptions_view(
    request: Request, 
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_admin)
):
    sessions = db.query(ChatSession).filter(ChatSession.user_id == current_user.id).order_by(ChatSession.created_at.desc()).all()
    return templates.TemplateResponse(
        request=request, name="settings_subscriptions.html", 
        context={"user": current_user, "sessions": sessions}
    )

@router.get("/api/subscriptions")
def list_subscriptions(db: Session = Depends(get_db), current_user: User = Depends(get_current_staff)):
    """Returns all plans. Used to populate settings tables and add-member dropdowns."""
    plans = db.query(SubscriptionPlan).order_by(SubscriptionPlan.price.asc()).all()
    return [{
        "id": p.id, 
        "name": p.name, 
        "price": p.price, 
        "duration_days": p.duration_days, 
        "is_active": p.is_active
    } for p in plans]

@router.post("/api/subscriptions")
def create_subscription(
    payload: SubscriptionPlanCreate, 
    db: Session = Depends(get_db), 
    current_user: User = Depends(get_current_admin)
):
    if db.query(SubscriptionPlan).filter(SubscriptionPlan.name.ilike(payload.name)).first():
        raise HTTPException(status_code=400, detail="A plan with this name already exists.")
        
    new_plan = SubscriptionPlan(**payload.model_dump())
    db.add(new_plan)
    db.commit()
    return {"status": "success", "message": "Subscription plan created."}

@router.put("/api/subscriptions/{plan_id}")
def update_subscription(
    plan_id: int, 
    payload: SubscriptionPlanUpdate, 
    db: Session = Depends(get_db), 
    current_user: User = Depends(get_current_admin)
):
    plan = db.query(SubscriptionPlan).filter(SubscriptionPlan.id == plan_id).first()
    if not plan: 
        raise HTTPException(status_code=404, detail="Plan not found.")
        
    update_data = payload.model_dump(exclude_unset=True)
    
    if 'name' in update_data and update_data['name'].lower() != plan.name.lower():
        if db.query(SubscriptionPlan).filter(SubscriptionPlan.name.ilike(update_data['name'])).first():
            raise HTTPException(status_code=400, detail="Plan name already exists.")
            
    for key, value in update_data.items():
        setattr(plan, key, value)
        
    db.commit()
    return {"status": "success", "message": "Subscription plan updated."}
    
@router.delete("/api/subscriptions/{plan_id}")
def delete_subscription(
    plan_id: int, 
    db: Session = Depends(get_db), 
    current_user: User = Depends(get_current_admin)
):
    plan = db.query(SubscriptionPlan).filter(SubscriptionPlan.id == plan_id).first()
    if not plan: 
        raise HTTPException(status_code=404, detail="Plan not found.")
        
    db.delete(plan)
    db.commit()
    return {"status": "success", "message": "Subscription plan deleted."}

@router.get("/settings/accessibility")
async def settings_accessibility_view(
    request: Request, 
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_staff)
):
    sessions = db.query(ChatSession).filter(ChatSession.user_id == current_user.id).order_by(ChatSession.created_at.desc()).all()
    
    return templates.TemplateResponse(
        request=request, name="settings_accessibility.html", 
        context={"user": current_user, "sessions": sessions}
    )