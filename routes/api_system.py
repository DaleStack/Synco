from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from core.database import get_db
from core.models import SystemConfig, Transaction, User
from core.schemas import SystemConfigUpdate
from core.security import get_current_admin

router = APIRouter(tags=["System API"])


@router.get("/api/logs")
def get_financial_logs(
    log_type: str = "daily",
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_admin),
):
    """Returns aggregated revenue logs grouped by day or month (SQLite & PostgreSQL compatible)."""
    date_fmt = "%Y-%m-%d" if log_type == "daily" else "%Y-%m"
    transactions = db.query(Transaction.transaction_date, Transaction.amount).all()

    grouped: dict[str, dict] = {}
    for tx_date, amount in transactions:
        if not tx_date:
            continue
        period = tx_date.strftime(date_fmt)
        if period not in grouped:
            grouped[period] = {"period": period, "tx_count": 0, "revenue": 0.0}
        grouped[period]["tx_count"] += 1
        grouped[period]["revenue"] += amount or 0.0

    return sorted(grouped.values(), key=lambda x: x["period"], reverse=True)


@router.get("/api/logs/{period}/summary")
def get_log_summary(
    period: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_admin),
):
    """Returns a tier-by-tier breakdown of revenue for a specific period (SQLite & PostgreSQL compatible)."""
    transactions = db.query(Transaction).all()

    breakdown: dict[str, dict] = {}
    total_revenue = 0.0

    for t in transactions:
        if not t.transaction_date:
            continue
        if not t.transaction_date.strftime("%Y-%m-%d").startswith(period):
            continue

        tier = t.tier_purchased.title()
        if tier not in breakdown:
            breakdown[tier] = {"count": 0, "revenue": 0.0}

        breakdown[tier]["count"] += 1
        breakdown[tier]["revenue"] += t.amount or 0.0
        total_revenue += t.amount or 0.0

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