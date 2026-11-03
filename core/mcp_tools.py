from datetime import datetime, timedelta, timezone
from fastmcp import FastMCP
from core.database import SessionLocal
from core.models import Member, Transaction, MemberStatus, SubscriptionPlan
from typing import List, Dict, Any
from core.logger import log_activity

# Initialize the MCP Server
mcp = FastMCP("Synco")

@mcp.tool()
def batch_register_members(registrations: List[Dict[str, Any]]) -> str:
    """
    Registers one or multiple brand new gym members and logs their payments.
    Accepts a list of dictionaries containing 'name' and 'tier'.
    Example: [{"name": "John Doe", "tier": "Daily Pass"}, {"name": "Jane Smith", "tier": "30-Day Monthly"}]
    """
    db = SessionLocal()
    results = []
    
    # We use User ID 1 (Admin) to track actions performed by the AI Agent
    AGENT_USER_ID = 1 
    
    try:
        for reg in registrations:
            name = reg.get("name")
            tier = reg.get("tier")
            
            if not name or not tier:
                results.append(f"Failed: Missing name or tier for {reg}")
                continue
            
            plan = db.query(SubscriptionPlan).filter(SubscriptionPlan.name.ilike(tier), SubscriptionPlan.is_active).first()
            if not plan:
                results.append(f"Failed ({name}): Invalid tier '{tier}'")
                continue
            
            existing = db.query(Member).filter(Member.name.ilike(name)).first()
            if existing:
                results.append(f"Failed ({name}): Member already exists. Use renew_subscription instead.")
                continue
            
            end_date = datetime.now(timezone.utc) + timedelta(days=plan.duration_days)
            
            # 1. Create Member
            new_member = Member(
                name=name,
                status=MemberStatus.active,
                subscription_end_date=end_date
            )
            db.add(new_member)
            db.flush() # Get ID without committing
            
            # 2. Log Payment
            transaction = Transaction(
                member_id=new_member.id,
                amount=plan.price,
                tier_purchased=plan.name,
                description=f"New member registration: {plan.name}"
            )
            db.add(transaction)
            
            # 3. Write to Activity Logs
            log_activity(
                db=db,
                user_id=AGENT_USER_ID,
                action="CREATE",
                target="Member",
                description=f"Agent registered {name} on {plan.name} plan."
            )
            
            results.append(f"Success: Registered {name} for '{plan.name}' until {end_date.strftime('%Y-%m-%d')}.")
            
        db.commit()
        return "\n".join(results)
    except Exception as e:
        db.rollback()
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
        existing = db.query(SubscriptionPlan).filter(SubscriptionPlan.name.ilike(name)).first()
        if existing:
            return f"Error: A plan named '{name}' already exists."
            
        new_plan = SubscriptionPlan(
            name=name,
            price=price,
            duration_days=duration_days,
            is_active=True
        )
        db.add(new_plan)
        
        # Log to Activity Table
        log_activity(
            db=db,
            user_id=AGENT_USER_ID,
            action="CREATE",
            target="SubscriptionPlan",
            description=f"Agent created new plan '{name}' for ₱{price} ({duration_days} days)."
        )
        
        db.commit()
        return f"Success: Created new subscription plan '{name}'."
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