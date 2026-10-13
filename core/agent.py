import ollama
from core.mcp_tools import mcp

# Define the model we are using
MODEL_NAME = "gemma4:31b-cloud"

# FastMCP provides an easy way to export tools to the format expected by LLM clients
tool_schemas = [tool.schema() for tool in mcp._tools.values()] 

def process_chat_message(messages: list[dict]) -> str:
    """
    Sends the conversation to Ollama. If Ollama decides to call a tool,
    this function intercepts it, executes the FastMCP tool, and sends the result back.
    """
    # 1. Send conversation and tools to Ollama
    response = ollama.chat(
        model=MODEL_NAME,
        messages=messages,
        tools=tool_schemas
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
            
            # Execute via FastMCP
            try:
                tool_result = mcp.call_tool(func_name, arguments)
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