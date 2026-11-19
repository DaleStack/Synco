from fastapi import APIRouter, Request, Depends
from fastapi.templating import Jinja2Templates
from sqlalchemy.orm import Session
from datetime import datetime, timedelta, timezone
from sqlalchemy import func, desc

from core.database import get_db
from core.models import (
    ChatMessage,
    ChatSession,
    User,
    Member,
    Transaction,
    MemberStatus,
    ActivityLog,
)
from core.security import get_current_staff, get_current_admin

router = APIRouter(tags=["UI Pages"])
templates = Jinja2Templates(directory="templates")


@router.get("/chat")
async def staff_chat_interface(
    request: Request,
    session_id: int | None = None,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_staff),
):
    sessions = (
        db.query(ChatSession)
        .filter(ChatSession.user_id == current_user.id)
        .order_by(ChatSession.created_at.desc())
        .all()
    )
    messages = []
    current_session = None
    if session_id:
        current_session = (
            db.query(ChatSession)
            .filter(
                ChatSession.id == session_id, ChatSession.user_id == current_user.id
            )
            .first()
        )
        if current_session:
            messages = (
                db.query(ChatMessage)
                .filter(ChatMessage.session_id == session_id)
                .order_by(ChatMessage.created_at.asc())
                .all()
            )

    return templates.TemplateResponse(
        request=request,
        name="chat.html",
        context={
            "user": current_user,
            "sessions": sessions,
            "current_session": current_session,
            "messages": messages,
        },
    )


@router.get("/members")
async def members_view(
    request: Request,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_staff),
):
    sessions = (
        db.query(ChatSession)
        .filter(ChatSession.user_id == current_user.id)
        .order_by(ChatSession.created_at.desc())
        .all()
    )
    return templates.TemplateResponse(
        request=request,
        name="members.html",
        context={"user": current_user, "sessions": sessions},
    )


@router.get("/admin/dashboard")
async def admin_dashboard(
    request: Request,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_admin),
):
    sessions = (
        db.query(ChatSession)
        .filter(ChatSession.user_id == current_user.id)
        .order_by(ChatSession.created_at.desc())
        .all()
    )

    now = datetime.now(timezone.utc)
    today_start = now.replace(hour=0, minute=0, second=0, microsecond=0)
    yesterday_start = today_start - timedelta(days=1)

    today_rev = (
        db.query(func.sum(Transaction.amount))
        .filter(Transaction.transaction_date >= today_start)
        .scalar()
        or 0.0
    )
    yesterday_rev = (
        db.query(func.sum(Transaction.amount))
        .filter(
            Transaction.transaction_date >= yesterday_start,
            Transaction.transaction_date < today_start,
        )
        .scalar()
        or 0.0
    )

    growth = (
        ((today_rev - yesterday_rev) / yesterday_rev) * 100
        if yesterday_rev > 0
        else (100.0 if today_rev > 0 else 0.0)
    )
    today_transactions = (
        db.query(Transaction)
        .filter(Transaction.transaction_date >= today_start)
        .count()
    )
    active_count = db.query(Member).filter(Member.status == MemberStatus.active).count()

    # Dynamic 3-day threshold for "Expiring Soon"
    # We add 4 days to today_start and use strictly LESS THAN (<)
    # to cover all the way up to 11:59:59 PM of the 3rd day.
    target_date = today_start + timedelta(days=4)

    expiring_count = (
        db.query(Member)
        .filter(
            Member.status == MemberStatus.active,
            Member.subscription_end_date >= today_start,
            Member.subscription_end_date < target_date,
        )
        .count()
    )

    # Fetch the actual members for the dashboard list
    expiring_members = (
        db.query(Member)
        .filter(
            Member.status == MemberStatus.active,
            Member.subscription_end_date >= today_start,
            Member.subscription_end_date < target_date,
        )
        .order_by(Member.subscription_end_date.asc())
        .limit(6)
        .all()
    )

    expired_members = (
        db.query(Member)
        .filter(Member.status == MemberStatus.expired)
        .order_by(Member.subscription_end_date.desc())
        .limit(6)
        .all()
    )

    trend_data = []
    max_rev = 0
    raw_trend = []
    for i in range(6, -1, -1):
        day_start = today_start - timedelta(days=i)
        day_end = day_start + timedelta(days=1)
        day_rev = (
            db.query(func.sum(Transaction.amount))
            .filter(
                Transaction.transaction_date >= day_start,
                Transaction.transaction_date < day_end,
            )
            .scalar()
            or 0.0
        )

        raw_trend.append({"day": day_start.strftime("%a"), "rev": day_rev})
        if day_rev > max_rev:
            max_rev = day_rev

    for item in raw_trend:
        height = (item["rev"] / max_rev * 100) if max_rev > 0 else 2
        trend_data.append(
            {"day": item["day"], "height": max(height, 2), "amount": item["rev"]}
        )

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
            "expiring_members": expiring_members,
            "trend_data": trend_data,
            "expired_members": expired_members,
        },
    )


@router.get("/admin/logs")
async def view_activity_logs(
    request: Request,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_admin),
):
    sessions = (
        db.query(ChatSession)
        .filter(ChatSession.user_id == current_user.id)
        .order_by(ChatSession.created_at.desc())
        .all()
    )

    # Fetch the latest 100 logs
    recent_logs = (
        db.query(ActivityLog).order_by(desc(ActivityLog.timestamp)).limit(100).all()
    )

    return templates.TemplateResponse(
        request=request,
        name="logs.html",
        context={"logs": recent_logs, "user": current_user, "sessions": sessions},
    )


@router.get("/settings/users")
async def settings_users_view(
    request: Request,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_admin),
):
    sessions = (
        db.query(ChatSession)
        .filter(ChatSession.user_id == current_user.id)
        .order_by(ChatSession.created_at.desc())
        .all()
    )
    all_users = db.query(User).order_by(User.id.asc()).all()

    return templates.TemplateResponse(
        request=request,
        name="settings_users.html",
        context={"user": current_user, "sessions": sessions, "system_users": all_users},
    )


@router.get("/settings/profile")
async def settings_profile_view(
    request: Request,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_staff),
):
    sessions = (
        db.query(ChatSession)
        .filter(ChatSession.user_id == current_user.id)
        .order_by(ChatSession.created_at.desc())
        .all()
    )

    return templates.TemplateResponse(
        request=request,
        name="settings_profile.html",
        context={"user": current_user, "sessions": sessions},
    )


@router.get("/settings/subscriptions")
async def settings_subscriptions_view(
    request: Request,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_admin),
):
    sessions = (
        db.query(ChatSession)
        .filter(ChatSession.user_id == current_user.id)
        .order_by(ChatSession.created_at.desc())
        .all()
    )
    return templates.TemplateResponse(
        request=request,
        name="settings_subscriptions.html",
        context={"user": current_user, "sessions": sessions},
    )


@router.get("/settings/accessibility")
async def settings_accessibility_view(
    request: Request,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_staff),
):
    sessions = (
        db.query(ChatSession)
        .filter(ChatSession.user_id == current_user.id)
        .order_by(ChatSession.created_at.desc())
        .all()
    )

    return templates.TemplateResponse(
        request=request,
        name="settings_accessibility.html",
        context={"user": current_user, "sessions": sessions},
    )


@router.get("/settings/archives")
async def settings_archives_view(
    request: Request,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_admin),  # Strictly Admin Only
):
    sessions = (
        db.query(ChatSession)
        .filter(ChatSession.user_id == current_user.id)
        .order_by(ChatSession.created_at.desc())
        .all()
    )
    return templates.TemplateResponse(
        request=request,
        name="archives.html",
        context={"user": current_user, "sessions": sessions},
    )
