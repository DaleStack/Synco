from apscheduler.schedulers.asyncio import AsyncIOScheduler
from datetime import datetime, timedelta, timezone
from core.database import SessionLocal
from core.models import Member, MemberStatus

scheduler = AsyncIOScheduler()
PH_TZ = timezone(timedelta(hours=8))


def get_ph_now_naive() -> datetime:
    """Return current Philippine time as a naive datetime to match SQLite storage."""
    return datetime.now(PH_TZ).replace(tzinfo=None)


async def update_expired_memberships():
    """Automatically update expired and expiring-soon memberships."""
    db = SessionLocal()
    try:
        now = get_ph_now_naive()
        expiring_threshold = now + timedelta(days=3)

        # 1. Mark both ACTIVE and EXPIRING SOON members as EXPIRED if end date has passed
        expired_members = (
            db.query(Member)
            .filter(
                Member.status.in_([MemberStatus.active, MemberStatus.expiring_soon]),
                Member.subscription_end_date.isnot(None),
                Member.subscription_end_date < now,
            )
            .all()
        )
        for member in expired_members:
            member.status = MemberStatus.expired

        # 2. Mark ACTIVE members within 3 days of expiration as EXPIRING SOON
        expiring_members = (
            db.query(Member)
            .filter(
                Member.status == MemberStatus.active,
                Member.subscription_end_date.isnot(None),
                Member.subscription_end_date >= now,
                Member.subscription_end_date <= expiring_threshold,
            )
            .all()
        )
        for member in expiring_members:
            member.status = MemberStatus.expiring_soon

        if expired_members or expiring_members:
            db.commit()
            print(
                f"[Background Task] Updated {len(expired_members)} expired, "
                f"{len(expiring_members)} expiring soon."
            )
    except Exception as e:
        db.rollback()
        print(f"[Background Task Error] Failed to update memberships: {e}")
    finally:
        db.close()


def start_scheduler():
    # Runs immediately on startup, then every 15 seconds (change to minutes=5 or cron for production)
    scheduler.add_job(
        update_expired_memberships,
        "interval",
        seconds=15,
        next_run_time=datetime.now(),
    )
    scheduler.start()


def shutdown_scheduler():
    scheduler.shutdown()