from datetime import datetime, timedelta, timezone
from fastmcp import FastMCP
from core.database import SessionLocal
from core.models import Member, Transaction, MemberStatus, SubscriptionPlan

# Initialize the MCP Server
mcp = FastMCP("Synco")

@mcp.tool()
def register_member(name: str, tier: str) -> str:
    """
    Registers a brand new gym member/client and logs the payment transaction.
    The tier must exactly match one of the active subscription plans.
    """
    db = SessionLocal()
    try:
        # Dynamically fetch the requested plan from the database
        plan = db.query(SubscriptionPlan).filter(SubscriptionPlan.name.ilike(tier), SubscriptionPlan.is_active).first()
        if not plan:
            # If AI hallucinates a plan, return the active ones so it can correct itself
            active_plans = [p.name for p in db.query(SubscriptionPlan).filter(SubscriptionPlan.is_active).all()]
            return f"Error: Invalid tier '{tier}'. Available active plans are: {', '.join(active_plans)}"
        
        # Check if member already exists
        existing = db.query(Member).filter(Member.name.ilike(name)).first()
        if existing:
            return f"Error: A member named {name} already exists. Please use renew_subscription instead."
        
        end_date = datetime.now(timezone.utc) + timedelta(days=plan.duration_days)
        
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
            amount=plan.price,
            tier_purchased=plan.name,
            description=f"New member registration: {plan.name}"
        )
        db.add(transaction)
        db.commit()
        
        return f"Success: Registered {name} for '{plan.name}'. Subscription is active until {end_date.strftime('%Y-%m-%d')}. Logged payment of ₱{plan.price}."
    except Exception as e:
        db.rollback()
        return f"Database error: {str(e)}"
    finally:
        db.close()

@mcp.tool()
def renew_subscription(name: str, tier: str) -> str:
    """
    Renews or changes an existing member's subscription tier and logs the payment.
    The tier must exactly match one of the active subscription plans.
    """
    db = SessionLocal()
    try:
        # Dynamically fetch the requested plan from the database
        plan = db.query(SubscriptionPlan).filter(SubscriptionPlan.name.ilike(tier), SubscriptionPlan.is_active).first()
        if not plan:
            active_plans = [p.name for p in db.query(SubscriptionPlan).filter(SubscriptionPlan.is_active).all()]
            return f"Error: Invalid tier '{tier}'. Available active plans are: {', '.join(active_plans)}"
            
        member = db.query(Member).filter(Member.name.ilike(name)).first()
        if not member:
            return f"Error: Member '{name}' not found. Please register them first."
            
        # If currently active, add days to existing end date. If expired, start from today.
        current_end = member.subscription_end_date
        now = datetime.now(timezone.utc)
        
        if current_end and current_end > now:
            new_end = current_end + timedelta(days=plan.duration_days)
        else:
            new_end = now + timedelta(days=plan.duration_days)
            
        member.subscription_end_date = new_end
        member.status = MemberStatus.active
        
        # Log the Transaction
        transaction = Transaction(
            member_id=member.id,
            amount=plan.price,
            tier_purchased=plan.name,
            description=f"Subscription renewal: {plan.name}"
        )
        db.add(transaction)
        db.commit()
        
        return f"Success: Renewed {name} for '{plan.name}'. Subscription extended to {new_end.strftime('%Y-%m-%d')}. Logged payment of ₱{plan.price}."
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
            member.status = MemberStatus.expired
            db.commit()
            return f"Access Denied: {name}'s subscription has expired. They need to renew."
    except Exception as e:
        return f"Database error: {str(e)}"
    finally:
        db.close()