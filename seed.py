from datetime import datetime, timedelta, timezone

from core.database import engine, SessionLocal
from core.models import Base, User, Member, RoleEnum, MemberStatus
from core.security import hash_password


def seed_database():
    Base.metadata.create_all(bind=engine)
    db = SessionLocal()
    try:
        print("Starting database seed...")

        # 1. Create Admin User
        admin_user = db.query(User).filter(User.username == "admin").first()
        if not admin_user:
            admin_user = User(
                username="admin",
                password_hash=hash_password("admin123"),
                role=RoleEnum.admin,
            )
            db.add(admin_user)
            print("✅ Admin created (username: admin, password: admin123)")

        # 2. Create Staff User
        staff_user = db.query(User).filter(User.username == "staff").first()
        if not staff_user:
            staff_user = User(
                username="staff",
                password_hash=hash_password("staff123"),
                role=RoleEnum.staff,
            )
            db.add(staff_user)
            print("✅ Staff created (username: staff, password: staff123)")

        # 3. Create Dummy Members (Notice contact_info is removed!)
        member1 = db.query(Member).filter(Member.name == "John Doe").first()
        if not member1:
            db.add(
                Member(
                    name="John Doe",
                    status=MemberStatus.active,
                    subscription_end_date=datetime.now(timezone.utc)
                    + timedelta(days=15),
                )
            )
            print("✅ Member created: John Doe (Active, expires in 15 days)")

        member2 = db.query(Member).filter(Member.name == "Jane Smith").first()
        if not member2:
            db.add(
                Member(
                    name="Jane Smith",
                    status=MemberStatus.expired,
                    subscription_end_date=datetime.now(timezone.utc)
                    - timedelta(days=2),
                )
            )
            print("✅ Member created: Jane Smith (Expired 2 days ago)")

        db.commit()
        print("\n🎉 Database seeded successfully!")

    except Exception as e:
        print(f"❌ Error seeding database: {e}")
        db.rollback()
    finally:
        db.close()


if __name__ == "__main__":
    seed_database()
