from datetime import datetime, timedelta, timezone
from core.mcp_tools import (
    batch_register_members,
    create_subscription_plan,
    renew_subscription,
    check_in_member,
    search_member_details,
    reconcile_member_statuses,
)
from core.models import Member, MemberStatus, Transaction, ActivityLog


def test_batch_register_and_smart_status(db_session, seed_base_data):
    result = batch_register_members([
        {"name": "Eik", "tier": "Daily Pass"},
        {"name": "Kie", "tier": "30-Day Monthly"},
        {"name": "BadPlan", "tier": "Nonexistent"},
    ])

    assert "Success: Registered Eik" in result
    assert "Success: Registered Kie" in result
    assert "Failed (BadPlan): Invalid tier" in result

    db_session.expire_all()
    eik = db_session.query(Member).filter_by(name="Eik").first()
    kie = db_session.query(Member).filter_by(name="Kie").first()

    assert eik.status == MemberStatus.expiring_soon  # 1-day plan -> Expiring Soon
    assert kie.status == MemberStatus.active         # 30-day plan -> Active
    assert db_session.query(Transaction).count() == 2
    assert db_session.query(ActivityLog).count() == 2


def test_create_plan_and_duplicate_rejection(db_session, seed_base_data):
    ok = create_subscription_plan("15-Day Pass", 550.0, 15)
    dup = create_subscription_plan("15-Day Pass", 550.0, 15)

    assert "Success" in ok
    assert "already exists" in dup


def test_renew_and_check_in_member(db_session, seed_base_data):
    now = datetime.now(timezone.utc).replace(tzinfo=None)
    expired_member = Member(
        name="Lam",
        status=MemberStatus.expired,
        subscription_end_date=now - timedelta(days=2),
    )
    db_session.add(expired_member)
    db_session.commit()

    denied = check_in_member("Lam")
    assert "Access Denied" in denied

    renewed = renew_subscription("Lam", "30-Day Monthly")
    assert "Success: Renewed Lam" in renewed

    granted = check_in_member("Lam")
    assert "Access Granted" in granted


def test_search_and_reconcile(db_session, seed_base_data):
    now = datetime.now(timezone.utc).replace(tzinfo=None)
    m = Member(
        name="Marii",
        status=MemberStatus.active,
        subscription_end_date=now - timedelta(hours=5),
    )
    db_session.add(m)
    db_session.commit()

    sweep = reconcile_member_statuses()
    assert "Updated 1 members to Expired" in sweep

    found = search_member_details("Marii")
    assert "Found Member: Marii" in found
    assert "Expired" in found