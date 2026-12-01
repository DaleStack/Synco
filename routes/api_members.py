import csv
from datetime import datetime, timedelta, timezone
import io

from fastapi import APIRouter, Depends, HTTPException, UploadFile, File
from fastapi.responses import StreamingResponse
from pydantic import BaseModel
from sqlalchemy.orm import Session

from core.background import get_ph_now_naive
from core.database import get_db
from core.models import Member, MemberStatus, RoleEnum, SubscriptionPlan, Transaction, User
from core.security import get_current_admin, get_current_staff
from core.logger import log_activity


class MemberCreate(BaseModel):
    name: str
    tier: str


router = APIRouter(prefix="/api/members", tags=["Members API"])


@router.get("/list")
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
    current_user: User = Depends(get_current_staff),
):
    """Server-side filtering, sorting, and pagination for the Members table."""

    # 1. DYNAMIC ARCHIVE FILTERING (Admin only for Archived view)
    if status_filter == "Archived":
        if current_user.role != RoleEnum.admin:
            raise HTTPException(
                status_code=403,
                detail="Admin privileges required to view archives.",
            )
        query = db.query(Member).filter(Member.status == MemberStatus.cancelled)
    else:
        query = db.query(Member).filter(Member.status != MemberStatus.cancelled)

        if status_filter != "All":
            if status_filter == "Active":
                query = query.filter(Member.status == MemberStatus.active)
            elif status_filter == "Expiring Soon":
                query = query.filter(Member.status == MemberStatus.expiring_soon)
            elif status_filter == "Expired":
                query = query.filter(Member.status == MemberStatus.expired)

    if search:
        query = query.filter(Member.name.ilike(f"%{search}%"))

    all_members = query.all()

    data = []
    now = datetime.now(timezone.utc)

    for m in all_members:
        tier = m.transactions[-1].tier_purchased if m.transactions else "unknown"
        tier_group = (
            "Daily"
            if "daily" in tier.lower() or "treadmill only" in tier.lower()
            else "Subscription"
        )

        if tab != "All" and tier_group != tab:
            continue

        if tier_filter != "All" and tier.lower() != tier_filter.lower():
            continue

        dynamic_status = m.status.value
        if m.status == MemberStatus.active and m.subscription_end_date:
            end_date_aware = (
                m.subscription_end_date.replace(tzinfo=timezone.utc)
                if not m.subscription_end_date.tzinfo
                else m.subscription_end_date
            )
            days_left = (end_date_aware - now).days

            if 0 <= days_left <= 3:
                dynamic_status = "expiring"

        data.append(
            {
                "id": m.id,
                "name": m.name,
                "tier": tier,
                "status": dynamic_status,
                "date": m.subscription_end_date.isoformat()
                if m.subscription_end_date
                else "0000-00-00",
                "date_str": m.subscription_end_date.strftime("%d %b %Y")
                if m.subscription_end_date
                else "N/A",
            }
        )

    is_asc = sort_asc.lower() == "true"
    if sort_col == "name":
        data.sort(key=lambda x: x["name"].lower(), reverse=not is_asc)
    elif sort_col == "date":
        data.sort(key=lambda x: x["date"], reverse=not is_asc)
    elif sort_col == "status":
        data.sort(key=lambda x: x["status"].lower(), reverse=not is_asc)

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
        "limit": limit,
    }


@router.post("")
def create_member_manual(
    payload: MemberCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_staff),
):
    plan = (
        db.query(SubscriptionPlan)
        .filter(SubscriptionPlan.name.ilike(payload.tier), SubscriptionPlan.is_active)
        .first()
    )

    if not plan:
        raise HTTPException(
            status_code=400, detail="Invalid or inactive subscription plan."
        )

    if (
        db.query(Member)
        .filter(
            Member.name.ilike(payload.name), Member.status != MemberStatus.cancelled
        )
        .first()
    ):
        raise HTTPException(
            status_code=400, detail=f"Member '{payload.name}' already exists."
        )

    now = get_ph_now_naive()
    end_date = now + timedelta(days=plan.duration_days)

    # Smart Status Assignment: 1-day plans immediately enter 'Expiring Soon'
    initial_status = (
        MemberStatus.expiring_soon
        if plan.duration_days <= 1
        else MemberStatus.active
    )

    new_member = Member(
        name=payload.name, status=initial_status, subscription_end_date=end_date
    )
    db.add(new_member)
    db.flush()

    db.add(
        Transaction(
            member_id=new_member.id,
            tier_purchased=plan.name,
            amount=plan.price,
            description=f"Manual registration: {plan.name}",
        )
    )

    log_activity(
        db=db,
        user_id=current_user.id,
        action="CREATE",
        target="Member",
        description=f"Staff '{current_user.username}' manually registered {new_member.name} for {plan.name}.",
    )

    db.commit()
    return {"status": "success", "message": "Member registered successfully."}


@router.delete("/{member_id}")
def delete_member(
    member_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_admin),
):
    member = db.query(Member).filter(Member.id == member_id).first()
    if not member:
        raise HTTPException(status_code=404, detail="Member not found.")

    member_name = member.name

    # SECURE SOFT DELETE: Change status instead of erasing data
    member.status = MemberStatus.cancelled

    log_activity(
        db=db,
        user_id=current_user.id,
        action="ARCHIVE",
        target="Member",
        description=f"Admin '{current_user.username}' archived member '{member_name}'. Financial records preserved.",
    )

    db.commit()
    return {"status": "success", "message": "Member archived securely."}


@router.get("/export")
def export_members_csv(
    db: Session = Depends(get_db), current_user: User = Depends(get_current_staff)
):
    members = db.query(Member).all()
    stream = io.StringIO()
    writer = csv.writer(stream)
    writer.writerow(["ID", "Name", "Status", "Expiration Date", "Latest Tier"])

    for m in members:
        tier = m.transactions[-1].tier_purchased if m.transactions else "Unknown"
        exp_date = (
            m.subscription_end_date.strftime("%Y-%m-%d")
            if m.subscription_end_date
            else "N/A"
        )
        writer.writerow([m.id, m.name, m.status.value, exp_date, tier])

    response = StreamingResponse(iter([stream.getvalue()]), media_type="text/csv")
    response.headers["Content-Disposition"] = "attachment; filename=synco_members.csv"
    return response


@router.post("/import")
async def import_members_csv(
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_staff),
):
    if not file.filename.endswith(".csv"):
        raise HTTPException(status_code=400, detail="Only .csv files are supported.")

    log_activity(
        db=db,
        user_id=current_user.id,
        action="CREATE",
        target="Member",
        description=f"Staff '{current_user.username}' executed a CSV bulk import.",
    )
    db.commit()

    return {"status": "success", "message": "File received for processing."}


@router.post("/{member_id}/restore")
def restore_member(
    member_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_admin),
):
    member = db.query(Member).filter(Member.id == member_id).first()
    if not member:
        raise HTTPException(status_code=404, detail="Member not found.")

    if member.status != MemberStatus.cancelled:
        raise HTTPException(status_code=400, detail="Member is not archived.")

    # Safely restore them to 'expired' so they can be renewed normally
    member.status = MemberStatus.expired

    log_activity(
        db=db,
        user_id=current_user.id,
        action="UPDATE",
        target="Member",
        description=f"Admin '{current_user.username}' restored member '{member.name}' from archives.",
    )

    db.commit()
    return {"status": "success", "message": "Member restored successfully."}