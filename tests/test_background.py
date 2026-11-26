import pytest
from datetime import timedelta
from core.background import update_expired_memberships, get_ph_now_naive
from core.models import Member, MemberStatus


@pytest.mark.asyncio
async def test_update_expired_and_expiring_memberships(db_session):
    now = get_ph_now_naive()

    m_past_active = Member(
        name="Past Active",
        status=MemberStatus.active,
        subscription_end_date=now - timedelta(days=1),
    )
    m_past_expiring = Member(
        name="Past Expiring",
        status=MemberStatus.expiring_soon,
        subscription_end_date=now - timedelta(hours=2),
    )
    m_soon = Member(
        name="Soon Active",
        status=MemberStatus.active,
        subscription_end_date=now + timedelta(days=2),
    )
    m_safe = Member(
        name="Safe Active",
        status=MemberStatus.active,
        subscription_end_date=now + timedelta(days=15),
    )
    m_archived = Member(
        name="Archived Member",
        status=MemberStatus.cancelled,
        subscription_end_date=now - timedelta(days=10),
    )

    db_session.add_all([m_past_active, m_past_expiring, m_soon, m_safe, m_archived])
    db_session.commit()

    await update_expired_memberships()

    db_session.expire_all()
    assert db_session.get(Member, m_past_active.id).status == MemberStatus.expired
    assert db_session.get(Member, m_past_expiring.id).status == MemberStatus.expired
    assert db_session.get(Member, m_soon.id).status == MemberStatus.expiring_soon
    assert db_session.get(Member, m_safe.id).status == MemberStatus.active
    assert db_session.get(Member, m_archived.id).status == MemberStatus.cancelled