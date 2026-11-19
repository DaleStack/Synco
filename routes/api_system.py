from fastapi import APIRouter, Depends
from sqlalchemy import func
from sqlalchemy.orm import Session

from core.database import get_db
from core.models import SystemConfig, Transaction, User
from core.schemas import SystemConfigUpdate
from core.security import get_current_admin, get_current_staff

router = APIRouter(tags=["System API"])


@router.get("/api/logs")
def get_financial_logs(
    log_type: str = "daily",
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_staff),
):
    """Returns aggregated revenue logs grouped by day or month."""
    # SQLite date formatting
    if log_type == "daily":
        date_expr = func.strftime("%Y-%m-%d", Transaction.transaction_date)
    else:
        date_expr = func.strftime("%Y-%m", Transaction.transaction_date)

    logs = (
        db.query(
            date_expr.label("period"),
            func.count(Transaction.id).label("tx_count"),
            func.sum(Transaction.amount).label("total_revenue"),
        )
        .group_by(date_expr)
        .order_by(date_expr.desc())
        .all()
    )

    return [
        {
            "period": log.period,
            "tx_count": log.tx_count,
            "revenue": log.total_revenue or 0,
        }
        for log in logs
    ]


@router.get("/api/logs/{period}/summary")
def get_log_summary(
    period: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_staff),
):
    """Returns a tier-by-tier breakdown of revenue for a specific period."""
    transactions = (
        db.query(Transaction)
        .filter(
            func.strftime("%Y-%m-%d", Transaction.transaction_date).startswith(period)
        )
        .all()
    )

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

    return {
        "period": period,
        "breakdown": breakdown_list,
        "total_revenue": total_revenue,
    }


# --- Profile & System Settings Endpoints ---


@router.get("/api/system/config")
def get_system_config(
    db: Session = Depends(get_db), current_user: User = Depends(get_current_admin)
):
    """Retrieves all global system configurations as a key-value dictionary."""
    configs = db.query(SystemConfig).all()
    return {c.key: c.value for c in configs}


@router.put("/api/system/config")
def update_system_config(
    payload: SystemConfigUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_admin),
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
