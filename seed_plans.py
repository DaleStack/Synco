from core.database import SessionLocal
from core.models import SubscriptionPlan

# The 7 original LCD HydroGym tiers
INITIAL_PLANS = [
    {"name": "Daily Pass", "price": 80.0, "duration_days": 1, "is_active": True},
    {
        "name": "Daily + Treadmill",
        "price": 120.0,
        "duration_days": 1,
        "is_active": True,
    },
    {"name": "Treadmill Only", "price": 50.0, "duration_days": 1, "is_active": True},
    {"name": "15-Day Half", "price": 500.0, "duration_days": 15, "is_active": True},
    {
        "name": "15-Day + Treadmill",
        "price": 700.0,
        "duration_days": 15,
        "is_active": True,
    },
    {"name": "30-Day Monthly", "price": 900.0, "duration_days": 30, "is_active": True},
    {
        "name": "30-Day + Treadmill",
        "price": 1200.0,
        "duration_days": 30,
        "is_active": True,
    },
]


def seed_database():
    db = SessionLocal()
    try:
        print("Starting subscription plan seed...")
        for plan_data in INITIAL_PLANS:
            # Check if it already exists to prevent duplicates
            existing = (
                db.query(SubscriptionPlan)
                .filter(SubscriptionPlan.name.ilike(plan_data["name"]))
                .first()
            )
            if not existing:
                plan = SubscriptionPlan(**plan_data)
                db.add(plan)
                print(f"Added plan: {plan_data['name']}")
            else:
                print(f"Plan already exists: {plan_data['name']}")

        db.commit()
        print("✅ Successfully seeded all subscription plans!")
    except Exception as e:
        db.rollback()
        print(f"❌ Error seeding database: {e}")
    finally:
        db.close()


if __name__ == "__main__":
    seed_database()
