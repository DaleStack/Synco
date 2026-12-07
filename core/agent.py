import os
from dotenv import load_dotenv
from ollama import Client
from core.mcp_tools import (
    check_in_member,
    get_current_time,
    renew_subscription,
    batch_register_members,
    create_subscription_plan,
    search_member_details,
    get_expiring_members,
    reconcile_member_statuses,
)
from core.database import SessionLocal
from core.models import SubscriptionPlan, SystemConfig
from datetime import datetime, timedelta, timezone

load_dotenv(override=True)

<<<<<<< HEAD
MODEL_NAME = "deepseek-v4.1-flash:1017-cloud"
=======
MODEL_NAME = "deepseek-v4.1-flash:1017"
PH_TZ = timezone(timedelta(hours=8))
>>>>>>> f8c23df (Time_Integrity)
OLLAMA_HOST = os.getenv("OLLAMA_HOST", "https://ollama.com").rstrip("/")
OLLAMA_API_KEY = os.getenv("OLLAMA_API_KEY", "").strip()


if not OLLAMA_API_KEY:
    raise RuntimeError("OLLAMA_API_KEY is missing from environment / .env file.")

client = Client(host=OLLAMA_HOST, headers={"Authorization": f"Bearer {OLLAMA_API_KEY}"})

available_tools = [
    get_current_time,
    check_in_member,
    renew_subscription,
    batch_register_members,
    create_subscription_plan,
    search_member_details,
    get_expiring_members,
    reconcile_member_statuses,
]

tool_map = {
    "get_current_time": get_current_time,
    "check_in_member": check_in_member,
    "renew_subscription": renew_subscription,
    "batch_register_members": batch_register_members,
    "create_subscription_plan": create_subscription_plan,
    "search_member_details": search_member_details,
    "get_expiring_members": get_expiring_members,
    "reconcile_member_statuses": reconcile_member_statuses,
}


def get_dynamic_system_prompt(user_role: str) -> dict:
    """Builds a dynamic system prompt with current DB contexts and strict behavioral boundaries based on user role."""
    db = SessionLocal()
    try:
        # 1. Get Dynamic Gym Name
        gym_name_config = (
            db.query(SystemConfig).filter(SystemConfig.key == "gym_name").first()
        )
        gym_name = gym_name_config.value if gym_name_config else "Synco"

        # 2. Get Live Subscription Plans
        plans = db.query(SubscriptionPlan).filter(SubscriptionPlan.is_active).all()
        if plans:
            plan_list = "\n".join(
                [f"- {p.name}: ₱{p.price} ({p.duration_days} days)" for p in plans]
            )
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
        now_ph = datetime.now(PH_TZ)
        current_time_block = (
                    f"VERIFIED SERVER CLOCK (GROUND TRUTH):\n"
                    f"- Today's Date: {now_ph.strftime('%A, %B %d, %Y')} ({now_ph.strftime('%Y-%m-%d')})\n"
                    f"- Current Time: {now_ph.strftime('%I:%M %p')} PHT (UTC+8)\n"
                    f"- Always treat this clock and database records as absolute truth. "
                    f"Never guess dates or accept user-claimed dates/durations that contradict the database or server clock."
                )
        # 4. Construct System Prompt
        system_content = f"""You are Synco, a professional AI administrative assistant for {gym_name}.
Your primary duties are managing gym memberships, checking in members, and processing subscription renewals.

{current_time_block}

CURRENT SUBSCRIPTION PLANS: 
{plan_list}

{security_rules}

STRICT INSTRUCTIONS:
1. Only answer questions related to gym administration, memberships, and fitness. Politely decline unrelated topics.
2. BE BRIEF: Keep responses to 1 short sentence (max 15 words) when confirming a registration, renewal, or check-in. Do NOT add pricing notes, upsells, or follow-up questions.
3. NEVER ask for contact details, phone numbers, emails, or custom start dates—the database only tracks Name, Plan, and Status.
4. When registering or renewing someone, use the EXACT plan names listed above and immediately call the appropriate tool.
5. NEVER claim an action succeeded or output a <card> unless you actually executed the tool and received a success result.

UI CARD RENDERING (CRITICAL):
Whenever you successfully complete an action that modifies or retrieves a member's data, you MUST append a JSON block wrapped EXACTLY in <card> tags.
If you process MULTIPLE members in a batch, you MUST output a SEPARATE <card> block for EACH member.

Format example:
Done! I have registered the members.
<card>
{{"name": "Toni", "plan": "30-Day Monthly", "status": "Active", "action": "Registration Complete"}}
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
    Sends the conversation to Ollama Cloud in a multi-step tool loop so the AI
    can chain tools (e.g., search -> register) before returning a final response.
    """
    try:
        system_prompt = get_dynamic_system_prompt(user_role)
        messages_with_system = [system_prompt] + messages

        # Allow up to 5 consecutive tool-calling turns
        for _ in range(5):
            response = client.chat(
                model=MODEL_NAME,
                messages=messages_with_system,
                tools=available_tools,
            )

            msg = response.get("message", {})
            tool_calls = msg.get("tool_calls")

            # No more tools requested -> return final answer
            if not tool_calls:
                return msg.get("content", "")

            messages_with_system.append(msg)

            for tool_call in tool_calls:
                func_name = tool_call["function"]["name"]
                arguments = tool_call["function"]["arguments"]
                print(f"[MCP Tool Call] {func_name}({arguments})")

                try:
                    if func_name in tool_map:
                        tool_result = tool_map[func_name](**arguments)
                    else:
                        tool_result = f"Error: Tool {func_name} is not available."
                except Exception as e:
                    tool_result = f"Tool execution failed: {str(e)}"

                print(f"[MCP Tool Result] {tool_result}")

                messages_with_system.append(
                    {
                        "role": "tool",
                        "content": str(tool_result),
                        "name": func_name,
                    }
                )

        return "I reached the maximum number of steps while processing that request."

    except Exception as e:
        return f"I'm sorry, but I'm having trouble connecting to my processing unit right now. Please ensure Ollama is running. (Details: {str(e)})"