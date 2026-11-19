from apscheduler.schedulers.asyncio import AsyncIOScheduler
from datetime import datetime, timezone
from core.database import SessionLocal
from core.models import Member, MemberStatus

scheduler = AsyncIOScheduler()


async def update_expired_memberships():
    """Background task to automatically mark memberships as expired at midnight."""
    db = SessionLocal()
    try:
        now = datetime.now(timezone.utc)

        # Find active members whose subscription end date has passed
        expired_members = (
            db.query(Member)
            .filter(
                Member.status == MemberStatus.active, Member.subscription_end_date < now
            )
            .all()
        )

        for member in expired_members:
            member.status = MemberStatus.expired

        db.commit()
        if expired_members:
            print(
                f"[Background Task] Successfully updated {len(expired_members)} expired members."
            )
    except Exception as e:
        db.rollback()
        print(f"[Background Task Error] Failed to update memberships: {e}")
    finally:
        # Ensure database session is always closed
        db.close()


def start_scheduler():
    # Schedule the job to run every day at 00:00 (Midnight)
    scheduler.add_job(update_expired_memberships, "interval", seconds=15)
    scheduler.start()


def shutdown_scheduler():
    scheduler.shutdown()
