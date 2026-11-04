import os
from dotenv import load_dotenv
from ollama import Client
from core.mcp_tools import (
    check_in_member, 
    renew_subscription, 
    batch_register_members, 
    create_subscription_plan,
    search_member_details,    
    get_expiring_members,
    reconcile_member_statuses
)
from core.database import SessionLocal
from core.models import SubscriptionPlan, SystemConfig

# Load environment variables from .env file
load_dotenv()

MODEL_NAME = "gemma4:31b-cloud"
OLLAMA_HOST = os.getenv("OLLAMA_HOST", "https://ollama.com")
OLLAMA_API_KEY = os.getenv("OLLAMA_API_KEY", "")

# Initialize the official cloud client
client_kwargs = {"host": OLLAMA_HOST}
if OLLAMA_API_KEY:
    client_kwargs["headers"] = {"Authorization": f"Bearer {OLLAMA_API_KEY}"}

client = Client(**client_kwargs)

available_tools = [
    check_in_member, 
    renew_subscription, 
    batch_register_members, 
    create_subscription_plan,
    search_member_details, 
    get_expiring_members,
    reconcile_member_statuses
]

tool_map = {
    "check_in_member": check_in_member,
    "renew_subscription": renew_subscription,
    "batch_register_members": batch_register_members,
    "create_subscription_plan": create_subscription_plan,
    "search_member_details": search_member_details,
    "get_expiring_members": get_expiring_members,
    "reconcile_member_statuses": reconcile_member_statuses
}

def get_dynamic_system_prompt(user_role: str) -> dict:
    """Builds a dynamic system prompt with current DB contexts and strict behavioral boundaries based on user role."""
    db = SessionLocal()
    try:
        # 1. Get Dynamic Gym Name
        gym_name_config = db.query(SystemConfig).filter(SystemConfig.key == "gym_name").first()
        gym_name = gym_name_config.value if gym_name_config else "Synco"
        
        # 2. Get Live Subscription Plans
        plans = db.query(SubscriptionPlan).filter(SubscriptionPlan.is_active).all()
        if plans:
            plan_list = "\n".join([f"- {p.name}: ₱{p.price} ({p.duration_days} days)" for p in plans])
        else:
            plan_list = "No active subscription plans available."
            
        # 3. Dynamic Security Context
        if user_role == "admin":
            security_rules = """
SECURITY CLEARANCE: ADMIN
You have permission to assist with modifying or deleting members. 
HOWEVER, you must NEVER execute a deletion or status override directly. 
Instead, output a confirmation card to ask the admin for approval. Use this exact format:
<card>
{"type": "confirmation", "action": "[suspend or delete]", "name": "[Exact Name]", "description": "[Write a brief dynamic message here, e.g., 'Are you sure you want to expire Mark's account?' or 'Confirm archival of John.']"}
</card>
"""
        else:
            security_rules = """
SECURITY CLEARANCE: STAFF
You are STRICTLY FORBIDDEN from updating, modifying, suspending, or deleting members.
If asked to do so, politely refuse and state that only Admins have this permission.
"""

        # 4. Construct System Prompt
        system_content = f"""You are Synco, a professional AI administrative assistant for {gym_name}.
Your primary duties are managing gym memberships, checking in members, and processing subscription renewals.

CURRENT SUBSCRIPTION PLANS: 
{plan_list}

{security_rules}

STRICT INSTRUCTIONS:
1. You must only answer questions related to gym administration, memberships, and fitness.
2. If a user asks about coding, general knowledge, or unrelated topics, politely decline and steer the conversation back to gym management.
3. Always ask for confirmation before making a database change if you are unsure of the user's intent.
4. When registering or renewing someone, you must use the EXACT plan names listed above.

UI CARD RENDERING (CRITICAL):
Whenever you successfully complete an action that modifies or retrieves a member's data, you MUST append a JSON block wrapped EXACTLY in <card> tags.
If you process MULTIPLE members in a batch, you MUST output a SEPARATE <card> block for EACH member.

Format example:
Done! I have registered the members.
<card>
{{"name": "Toni", "plan": "30-Day Monthly", "status": "Active", "action": "Registration Complete", "time": "08:30 AM"}}
</card>

CRITICAL RULES:
1. NEVER output raw JSON without the <card> tags.
2. NEVER group names into an array like "members": ["Toni", "Jyn"]. You MUST use individual cards with the "name" key.
3. NEVER use markdown blockticks (```json) inside or around the <card> tags.
4. When performing SEARCHES or listing multiple expiring members, DO NOT use <card> tags. Just list them clearly in standard text. ONLY use <card> tags for Registration, Renewal, Check-in logs, or Confirmation Prompts.
"""
        return {"role": "system", "content": system_content}
    finally:
        db.close()

def process_chat_message(messages: list[dict], user_role: str) -> str:
    """
    Sends the conversation to Ollama Cloud. If the model calls a FastMCP tool,
    this function intercepts it, executes the local tool, and sends the result back.
    """
    try:
        # Inject dynamic system boundary at the start of the LLM message array
        system_prompt = get_dynamic_system_prompt(user_role)
        messages_with_system = [system_prompt] + messages
        
        # 1. Send conversation and tools using the cloud client
        response = client.chat(
            model=MODEL_NAME,
            messages=messages_with_system,
            tools=available_tools
        )

        # 2. Check if the model wants to call a tool
        if response.get("message", {}).get("tool_calls"):
            tool_calls = response["message"]["tool_calls"]
            
            # We append to both tracking arrays so the AI keeps history context
            messages.append(response["message"]) 
            messages_with_system.append(response["message"]) 
            
            for tool_call in tool_calls:
                func_name = tool_call["function"]["name"]
                arguments = tool_call["function"]["arguments"]
                
                try:
                    if func_name in tool_map:
                        tool_result = tool_map[func_name](**arguments)
                    else:
                        tool_result = f"Error: Tool {func_name} is not available."
                except Exception as e:
                    tool_result = f"Tool execution failed: {str(e)}"
                
                tool_message = {
                    "role": "tool",
                    "content": str(tool_result),
                    "name": func_name
                }
                messages.append(tool_message)
                messages_with_system.append(tool_message)
            
            # 3. Send the local tool results back to the cloud to generate a final response
            final_response = client.chat(
                model=MODEL_NAME,
                messages=messages_with_system
            )
            return final_response["message"]["content"]
        
        return response["message"]["content"]
        
    except Exception as e:
        # Phase 6: Graceful fallback error handling so the UI doesn't break
        return f"I'm sorry, but I'm having trouble connecting to my processing unit right now. Please ensure Ollama is running. (Details: {str(e)})"