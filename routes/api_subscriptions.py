from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from core.database import get_db
from core.models import SubscriptionPlan, User
from core.schemas import SubscriptionPlanCreate, SubscriptionPlanUpdate
from core.security import get_current_admin, get_current_staff


router = APIRouter(prefix="/api/subscriptions", tags=["Subscriptions API"])


@router.get("")
def list_subscriptions(
    db: Session = Depends(get_db), current_user: User = Depends(get_current_staff)
):
    """Returns all plans. Used to populate settings tables and add-member dropdowns."""
    plans = db.query(SubscriptionPlan).order_by(SubscriptionPlan.price.asc()).all()
    return [
        {
            "id": p.id,
            "name": p.name,
            "price": p.price,
            "duration_days": p.duration_days,
            "is_active": p.is_active,
        }
        for p in plans
    ]


@router.post("")
def create_subscription(
    payload: SubscriptionPlanCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_admin),
):
    if (
        db.query(SubscriptionPlan)
        .filter(SubscriptionPlan.name.ilike(payload.name))
        .first()
    ):
        raise HTTPException(
            status_code=400, detail="A plan with this name already exists."
        )

    new_plan = SubscriptionPlan(**payload.model_dump())
    db.add(new_plan)
    db.commit()
    return {"status": "success", "message": "Subscription plan created."}


@router.put("/{plan_id}")
def update_subscription(
    plan_id: int,
    payload: SubscriptionPlanUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_admin),
):
    plan = db.query(SubscriptionPlan).filter(SubscriptionPlan.id == plan_id).first()
    if not plan:
        raise HTTPException(status_code=404, detail="Plan not found.")

    update_data = payload.model_dump(exclude_unset=True)

    if "name" in update_data and update_data["name"].lower() != plan.name.lower():
        if (
            db.query(SubscriptionPlan)
            .filter(SubscriptionPlan.name.ilike(update_data["name"]))
            .first()
        ):
            raise HTTPException(status_code=400, detail="Plan name already exists.")

    for key, value in update_data.items():
        setattr(plan, key, value)

    db.commit()
    return {"status": "success", "message": "Subscription plan updated."}


@router.delete("/{plan_id}")
def delete_subscription(
    plan_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_admin),
):
    plan = db.query(SubscriptionPlan).filter(SubscriptionPlan.id == plan_id).first()
    if not plan:
        raise HTTPException(status_code=404, detail="Plan not found.")

    db.delete(plan)
    db.commit()
    return {"status": "success", "message": "Subscription plan deleted."}
