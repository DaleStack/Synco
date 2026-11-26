from unittest.mock import patch
from core.agent import get_dynamic_system_prompt, process_chat_message


def test_dynamic_system_prompt_rbac(db_session, seed_base_data):
    admin_prompt = get_dynamic_system_prompt("admin")["content"]
    staff_prompt = get_dynamic_system_prompt("staff")["content"]

    assert "LCD HydroGym" in admin_prompt
    assert "30-Day Monthly" in admin_prompt
    assert "SECURITY CLEARANCE: ADMIN" in admin_prompt
    assert "SECURITY CLEARANCE: STAFF" in staff_prompt


def test_process_chat_message_tool_loop(db_session, seed_base_data):
    # Turn 1: model requests tool call; Turn 2: model returns final text
    fake_responses = [
        {
            "message": {
                "role": "assistant",
                "content": "",
                "tool_calls": [
                    {
                        "function": {
                            "name": "batch_register_members",
                            "arguments": {
                                "registrations": [{"name": "Toni", "tier": "30-Day Monthly"}]
                            },
                        }
                    }
                ],
            }
        },
        {
            "message": {
                "role": "assistant",
                "content": "Done! Toni has been registered.",
            }
        },
    ]

    with patch("core.agent.client.chat", side_effect=fake_responses) as mock_chat:
        reply = process_chat_message(
            [{"role": "user", "content": "Register Toni for 30-Day Monthly"}],
            user_role="staff",
        )

    assert "Toni" in reply
    assert mock_chat.call_count == 2