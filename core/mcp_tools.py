from datetime import datetime, timedelta, timezone
from fastmcp import FastMCP
from core.database import SessionLocal
from core.models import Member, Transaction, MemberStatus

# Initialize the MCP Server (This allows external clients to connect later if needed)
mcp = FastMCP("Synco")

# LCD HydroGym Subscription Tiers
# (Adjust the 'price' values to match your actual PHP rates)
TIER_MAP = {
    "daily": {"days": 1, "price": 80.0},
    "daily-with treadmill": {"days": 1, "price": 120.0},
    "half-month": {"days": 15, "price": 500.0},
    "half-month with treadmill": {"days": 15, "price": 700.0},
    "monthly": {"days": 30, "price": 900.0},
    "monthly with treadmill": {"days": 30, "price": 1200.0},
    "treadmill only": {"days": 1, "price": 50.0}
}

@mcp.tool()
def register_member(name: str, tier: str) -> str:
    """
    Registers a brand new gym member/client and logs the payment transaction.
    Available tiers: 'daily', 'daily-with treadmill', 'half-month', 'half-month with treadmill', 'monthly', 'monthly with treadmill', 'treadmill only'.
    """
    tier_key = tier.lower()
    if tier_key not in TIER_MAP:
        return f"Error: Invalid tier. Available tiers are: {', '.join(TIER_MAP.keys())}"
    
    db = SessionLocal()
    try:
        # Check if member already exists
        existing = db.query(Member).filter(Member.name.ilike(name)).first()
        if existing:
            return f"Error: A member named {name} already exists. Please use renew_subscription instead."
        
        tier_data = TIER_MAP[tier_key]
        end_date = datetime.now(timezone.utc) + timedelta(days=tier_data["days"])
        
        # 1. Create the Member
        new_member = Member(
            name=name,
            status=MemberStatus.active,
            subscription_end_date=end_date
        )
        db.add(new_member)
        db.flush() # Get the new member ID without committing yet
        
        # 2. Log the Transaction for the Admin Dashboard
        transaction = Transaction(
            member_id=new_member.id,
            amount=tier_data["price"],
            tier_purchased=tier_key,
            description=f"New member registration: {tier_key}"
        )
        db.add(transaction)
        db.commit()
        
        return f"Success: Registered {name} for '{tier_key}'. Subscription is active until {end_date.strftime('%Y-%m-%d')}. Logged payment of ₱{tier_data['price']}."
    except Exception as e:
        db.rollback()
        return f"Database error: {str(e)}"
    finally:
        db.close()

@mcp.tool()
def renew_subscription(name: str, tier: str) -> str:
    """
    Renews or changes an existing member's subscription tier and logs the payment.
    Available tiers: 'daily', 'daily-with treadmill', 'half-month', 'half-month with treadmill', 'monthly', 'monthly with treadmill', 'treadmill only'.
    """
    tier_key = tier.lower()
    if tier_key not in TIER_MAP:
        return f"Error: Invalid tier. Available tiers are: {', '.join(TIER_MAP.keys())}"
        
    db = SessionLocal()
    try:
        member = db.query(Member).filter(Member.name.ilike(name)).first()
        if not member:
            return f"Error: Member '{name}' not found. Please register them first."
            
        tier_data = TIER_MAP[tier_key]
        
        # If currently active, add days to existing end date. If expired, start from today.
        current_end = member.subscription_end_date
        now = datetime.now(timezone.utc)
        
        if current_end and current_end > now:
            new_end = current_end + timedelta(days=tier_data["days"])
        else:
            new_end = now + timedelta(days=tier_data["days"])
            
        member.subscription_end_date = new_end
        member.status = MemberStatus.active
        
        # Log the Transaction
        transaction = Transaction(
            member_id=member.id,
            amount=tier_data["price"],
            tier_purchased=tier_key,
            description=f"Subscription renewal: {tier_key}"
        )
        db.add(transaction)
        db.commit()
        
        return f"Success: Renewed {name} for '{tier_key}'. Subscription extended to {new_end.strftime('%Y-%m-%d')}. Logged payment of ₱{tier_data['price']}."
    except Exception as e:
        db.rollback()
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
        member = db.query(Member).filter(Member.name.ilike(name)).first()
        if not member:
            return f"Error: Member '{name}' not found."
            
        now = datetime.now(timezone.utc)
        if member.subscription_end_date and member.subscription_end_date > now:
            days_left = (member.subscription_end_date - now).days
            return f"Access Granted: {name} has an active subscription with {days_left} days remaining."
        else:
            # Update status to expired if we catch it during a check-in
            member.status = MemberStatus.expired
            db.commit()
            return f"Access Denied: {name}'s subscription has expired. They need to renew."
    except Exception as e:
        return f"Database error: {str(e)}"
    finally:
        db.close()