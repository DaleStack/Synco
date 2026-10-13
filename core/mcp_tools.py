from fastmcp import FastMCP
from datetime import datetime, timedelta, timezone
from core.database import SessionLocal
from core.models import Member, Transaction, SubscriptionTier, MemberStatus

# Initialize FastMCP Server
mcp = FastMCP("Synco Gym Agent")

@mcp.tool()
def check_in_member(member_name: str) -> str:
    """
    Checks in a gym member by name. Validates if they exist and if their subscription is active.
    """
    with SessionLocal() as db:
        # Simple case-insensitive search
        member = db.query(Member).filter(Member.name.ilike(f"%{member_name}%")).first()
        
        if not member:
            return f"Error: Could not find a member named {member_name}."
        
        if member.status == MemberStatus.expired:
            return f"{member.name}'s subscription is expired. They need to renew before checking in."
        
        # TODO: Add attendance logging here later if needed
        return f"Successfully checked in {member.name}. Status is {member.status.value}."

@mcp.tool()
def renew_subscription(member_name: str, tier: str) -> str:
    """
    Renews a member's subscription. Tier must be exactly 'Drop-in', '15-Day', or '30-Day'.
    """
    valid_tiers = {
        "Drop-in": (1, 50.0), # Example prices, adjust as needed
        "15-Day": (15, 600.0),
        "30-Day": (30, 1000.0)
    }
    
    if tier not in valid_tiers:
        return f"Error: Invalid tier '{tier}'. Must be Drop-in, 15-Day, or 30-Day."

    days_to_add, amount = valid_tiers[tier]

    with SessionLocal() as db:
        member = db.query(Member).filter(Member.name.ilike(f"%{member_name}%")).first()
        if not member:
            return f"Error: Could not find a member named {member_name}."

        # Calculate new expiration date
        now = datetime.now(timezone.utc)
        if member.subscription_end_date and member.subscription_end_date > now:
            # Append to existing time
            member.subscription_end_date += timedelta(days=days_to_add)
        else:
            # Start fresh from today
            member.subscription_end_date = now + timedelta(days=days_to_add)
        
        member.status = MemberStatus.active

        # Log the transaction
        new_tx = Transaction(
            member_id=member.id,
            tier=SubscriptionTier(tier),
            amount=amount
        )
        db.add(new_tx)
        db.commit()

        return f"Success: Renewed {member.name} for {tier}. Expiration updated to {member.subscription_end_date.strftime('%Y-%m-%d')}."