import os
from dotenv import load_dotenv
from ollama import Client
from core.mcp_tools import check_in_member, renew_subscription, register_member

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

available_tools = [check_in_member, renew_subscription, register_member]

tool_map = {
    "check_in_member": check_in_member,
    "renew_subscription": renew_subscription,
    "register_member": register_member
}

def process_chat_message(messages: list[dict]) -> str:
    """
    Sends the conversation to Ollama Cloud. If the model calls a FastMCP tool,
    this function intercepts it, executes the local tool, and sends the result back.
    """
    # 1. Send conversation and tools using the cloud client
    response = client.chat(
        model=MODEL_NAME,
        messages=messages,
        tools=available_tools
    )

    # 2. Check if the model wants to call a tool
    if response.get("message", {}).get("tool_calls"):
        tool_calls = response["message"]["tool_calls"]
        
        messages.append(response["message"])
        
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
            
            messages.append({
                "role": "tool",
                "content": str(tool_result),
                "name": func_name
            })
        
        # 3. Send the local tool results back to the cloud to generate a final response
        final_response = client.chat(
            model=MODEL_NAME,
            messages=messages
        )
        return final_response["message"]["content"]
    
    return response["message"]["content"]