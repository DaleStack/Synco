import ollama
from core.mcp_tools import check_in_member, renew_subscription

# Define the model we are using
MODEL_NAME = "gemma4:31b-cloud"

# Ollama automatically parses type hints and docstrings into JSON Schema!
# We just pass the actual functions in a list.
available_tools = [check_in_member, renew_subscription]

# Create a dictionary to easily map the string name returned by the LLM to the actual function
tool_map = {
    "check_in_member": check_in_member,
    "renew_subscription": renew_subscription
}

def process_chat_message(messages: list[dict]) -> str:
    """
    Sends the conversation to Ollama. If Ollama decides to call a tool,
    this function intercepts it, executes the tool, and sends the result back.
    """
    # 1. Send conversation and tools to Ollama
    response = ollama.chat(
        model=MODEL_NAME,
        messages=messages,
        tools=available_tools
    )

    # 2. Check if the model wants to call a tool
    if response.get("message", {}).get("tool_calls"):
        tool_calls = response["message"]["tool_calls"]
        
        # Append the assistant's tool call request to the message history
        messages.append(response["message"])
        
        # Execute each requested tool
        for tool_call in tool_calls:
            func_name = tool_call["function"]["name"]
            arguments = tool_call["function"]["arguments"]
            
            # Execute the tool safely
            try:
                if func_name in tool_map:
                    # Execute the Python function directly with the parsed arguments
                    tool_result = tool_map[func_name](**arguments)
                else:
                    tool_result = f"Error: Tool {func_name} is not available."
            except Exception as e:
                tool_result = f"Tool execution failed: {str(e)}"
            
            # Append the tool's output to the message history
            messages.append({
                "role": "tool",
                "content": str(tool_result),
                "name": func_name
            })
        
        # 3. Send the tool results back to Ollama to generate a final response
        final_response = ollama.chat(
            model=MODEL_NAME,
            messages=messages
        )
        return final_response["message"]["content"]
    
    # If no tools were called, just return the text response
    return response["message"]["content"]