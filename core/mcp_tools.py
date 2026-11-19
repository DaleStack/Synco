from typing import List, Dict, Any
from datetime import datetime, timedelta, timezone
from fastmcp import FastMCP
from core.database import SessionLocal
from core.models import Member, Transaction, MemberStatus, SubscriptionPlan
from core.logger import log_activity

mcp = FastMCP("Synco")


@mcp.tool()
def batch_register_members(registrations: List[Dict[str, Any]]) -> str:
    """
    Registers one or multiple brand new gym members and logs their payments.
    Accepts a list of dictionaries containing 'name' and 'tier'.
    """
    db = SessionLocal()
    results = []
    AGENT_USER_ID = 1

    try:
        for reg in registrations:
            name = reg.get("name")
            tier = reg.get("tier")

            if not name or not tier:
                results.append(f"Failed: Missing name or tier for {reg}")
                continue

            plan = (
                db.query(SubscriptionPlan)
                .filter(SubscriptionPlan.name.ilike(tier), SubscriptionPlan.is_active)
                .first()
            )
            if not plan:
                results.append(f"Failed ({name}): Invalid tier '{tier}'")
                continue

            existing = db.query(Member).filter(Member.name.ilike(name)).first()
            if existing:
                results.append(
                    f"Failed ({name}): Member already exists. Use renew_subscription instead."
                )
                continue

            # Modern UTC datetime, stripped of tzinfo for SQLite compatibility
            now = datetime.now(timezone.utc).replace(tzinfo=None)
            end_date = now + timedelta(days=plan.duration_days)

            # Smart Status Assignment: If the plan is short (e.g., 1 day), they are immediately 'expiring soon'
            initial_status = (
                MemberStatus.expiring_soon
                if plan.duration_days <= 1
                else MemberStatus.active
            )

            new_member = Member(
                name=name, status=initial_status, subscription_end_date=end_date
            )
            db.add(new_member)
            db.flush()

            transaction = Transaction(
                member_id=new_member.id,
                amount=plan.price,
                tier_purchased=plan.name,
                description=f"New member registration: {plan.name}",
            )
            db.add(transaction)

            log_activity(
                db=db,
                user_id=AGENT_USER_ID,
                action="CREATE",
                target="Member",
                description=f"Agent registered {name} on {plan.name} plan.",
            )

            results.append(
                f"Success: Registered {name} for '{plan.name}' until {end_date.strftime('%Y-%m-%d')}."
            )

        db.commit()
        return "\n".join(results)
    except Exception as e:
        db.rollback()
        print(f"TOOL ERROR (batch_register): {str(e)}")  # Prints to your terminal
        return f"Database error during batch registration: {str(e)}"
    finally:
        db.close()


@mcp.tool()
def create_subscription_plan(name: str, price: float, duration_days: int) -> str:
    """
    Creates a new subscription plan/tier in the gym system.
    """
    db = SessionLocal()
    AGENT_USER_ID = 1

    try:
        existing = (
            db.query(SubscriptionPlan).filter(SubscriptionPlan.name.ilike(name)).first()
        )
        if existing:
            return f"Error: A plan named '{name}' already exists."

        new_plan = SubscriptionPlan(
            name=name, price=price, duration_days=duration_days, is_active=True
        )
        db.add(new_plan)

        log_activity(
            db=db,
            user_id=AGENT_USER_ID,
            action="CREATE",
            target="SubscriptionPlan",
            description=f"Agent created new plan '{name}' for ₱{price} ({duration_days} days).",
        )

        db.commit()
        return f"Success: Created new subscription plan '{name}'."
    except Exception as e:
        db.rollback()
        print(f"TOOL ERROR (create_plan): {str(e)}")
        return f"Database error: {str(e)}"
    finally:
        db.close()


@mcp.tool()
def renew_subscription(name: str, tier: str) -> str:
    """
    Renews or changes an existing member's subscription tier and logs the payment.
    """
    db = SessionLocal()
    try:
        plan = (
            db.query(SubscriptionPlan)
            .filter(SubscriptionPlan.name.ilike(tier), SubscriptionPlan.is_active)
            .first()
        )
        if not plan:
            active_plans = [
                p.name
                for p in db.query(SubscriptionPlan)
                .filter(SubscriptionPlan.is_active)
                .all()
            ]
            return f"Error: Invalid tier '{tier}'. Available active plans are: {', '.join(active_plans)}"

        member = db.query(Member).filter(Member.name.ilike(name)).first()
        if not member:
            return f"Error: Member '{name}' not found. Please register them first."

        current_end = member.subscription_end_date
        now = datetime.now(timezone.utc).replace(tzinfo=None)

        if current_end and current_end > now:
            new_end = current_end + timedelta(days=plan.duration_days)
        else:
            new_end = now + timedelta(days=plan.duration_days)

        member.subscription_end_date = new_end

        # Smart Status Assignment
        member.status = (
            MemberStatus.expiring_soon
            if plan.duration_days <= 1
            else MemberStatus.active
        )

        transaction = Transaction(
            member_id=member.id,
            amount=plan.price,
            tier_purchased=plan.name,
            description=f"Subscription renewal: {plan.name}",
        )
        db.add(transaction)

        log_activity(
            db=db,
            user_id=1,
            action="UPDATE",
            target="Member",
            description=f"Agent renewed {name} for {plan.name}",
        )
        db.commit()

        return f"Success: Renewed {name} for '{plan.name}'. Subscription extended to {new_end.strftime('%Y-%m-%d')}. Logged payment of ₱{plan.price}."
    except Exception as e:
        db.rollback()
        print(f"TOOL ERROR (renew): {str(e)}")
        return f"Database error: {str(e)}"
    finally:
        db.close()


@mcp.tool()
def check_in_member(name: str) -> str:
    """
    Checks the status of a member to see if they are allowed to enter the gym.
    """
    db = SessionLocal()
    try:
        member = db.query(Member).filter(Member.name.ilike(f"%{name}%")).first()
        if not member:
            return f"Error: Member '{name}' not found."

        now = datetime.now(timezone.utc).replace(tzinfo=None)

        if member.subscription_end_date and member.subscription_end_date > now:
            days_left = (member.subscription_end_date - now).days
            return f"Access Granted: {member.name} has an active subscription with {days_left} days remaining."
        else:
            member.status = MemberStatus.expired
            db.commit()
            return f"Access Denied: {member.name}'s subscription has expired. They need to renew."
    except Exception as e:
        print(f"TOOL ERROR (check_in): {str(e)}")
        return f"Database error: {str(e)}"
    finally:
        db.close()


@mcp.tool()
def search_member_details(name: str) -> str:
    """
    Searches for a specific gym member by name to retrieve their exact status, plan, and expiration date.
    """
    db = SessionLocal()
    try:
        member = db.query(Member).filter(Member.name.ilike(f"%{name}%")).first()

        if not member:
            return f"No member found matching the name '{name}'."

        expiry = (
            member.subscription_end_date.strftime("%Y-%m-%d")
            if member.subscription_end_date
            else "No expiration set"
        )
        status_val = (
            member.status.value
            if hasattr(member.status, "value")
            else str(member.status)
        )

        return (
            f"Found Member: {member.name}\n"
            f"Status: {status_val.capitalize()}\n"
            f"Subscription Expires: {expiry}"
        )
    except Exception as e:
        print(f"TOOL ERROR (search): {str(e)}")
        return f"Database error during search: {str(e)}"
    finally:
        db.close()


@mcp.tool()
def get_expiring_members(days_out: int = 7) -> str:
    """
    Retrieves a list of all active members whose subscriptions will expire within the specified number of days.
    """
    db = SessionLocal()
    try:
        now = datetime.now(timezone.utc).replace(tzinfo=None)
        target_date = now + timedelta(days=days_out)

        expiring = (
            db.query(Member)
            .filter(
                Member.status == MemberStatus.active,
                Member.subscription_end_date <= target_date,
                Member.subscription_end_date >= now,
            )
            .all()
        )

        if not expiring:
            return f"No active members are expiring within the next {days_out} days."

        results = [f"Members expiring within {days_out} days:"]
        for m in expiring:
            expiry_str = m.subscription_end_date.strftime("%Y-%m-%d")
            days_left = (m.subscription_end_date - now).days
            results.append(f"- {m.name} (Expires in {days_left} days on {expiry_str})")

        return "\n".join(results)
    except Exception as e:
        print(f"TOOL ERROR (get_expiring): {str(e)}")
        return f"Database error while fetching expiring members: {str(e)}"
    finally:
        db.close()


@mcp.tool()
def reconcile_member_statuses() -> str:
    """
    Scans the database and automatically corrects all member statuses based on their exact expiration dates.
    - Changes to 'Expired' if their time has passed.
    - Changes to 'Expiring Soon' if they expire within the next 24 hours (like Daily Passes).
    - Ensures valid members are 'Active'.
    Run this whenever asked to sweep, reconcile, or update statuses.
    """
    db = SessionLocal()
    AGENT_USER_ID = 1

    try:
        now = datetime.now(timezone.utc).replace(tzinfo=None)
        warning_threshold = now + timedelta(hours=24)  # 24-hour warning window

        expired_count = 0
        expiring_soon_count = 0

        # Get everyone who isn't permanently cancelled
        members = db.query(Member).filter(Member.status != MemberStatus.cancelled).all()

        for member in members:
            if not member.subscription_end_date:
                continue

            # 1. Past their date -> Expired
            if member.subscription_end_date < now:
                if member.status != MemberStatus.expired:
                    member.status = MemberStatus.expired
                    expired_count += 1
                    log_activity(
                        db=db,
                        user_id=AGENT_USER_ID,
                        action="UPDATE",
                        target="Member",
                        description=f"Agent auto-reconciled {member.name} to Expired.",
                    )

            # 2. Within 24 hours -> Expiring Soon
            elif member.subscription_end_date <= warning_threshold:
                if member.status != MemberStatus.expiring_soon:
                    member.status = MemberStatus.expiring_soon
                    expiring_soon_count += 1
                    log_activity(
                        db=db,
                        user_id=AGENT_USER_ID,
                        action="UPDATE",
                        target="Member",
                        description=f"Agent auto-reconciled {member.name} to Expiring Soon.",
                    )

            # 3. Plenty of time left -> Active
            else:
                if member.status != MemberStatus.active:
                    member.status = MemberStatus.active

        db.commit()
        return f"System Sweep Complete: Updated {expired_count} members to Expired, and {expiring_soon_count} members to Expiring Soon."
    except Exception as e:
        db.rollback()
        print(f"TOOL ERROR (reconcile): {str(e)}")
        return f"Database error during reconciliation: {str(e)}"
    finally:
        db.close()
