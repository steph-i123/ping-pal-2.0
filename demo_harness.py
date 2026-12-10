"""
Standalone demo harness for Pingpal's core pipeline.

Runs the REAL ChatHandler -> FixLoop -> PingpalToolRegistry code with a
scripted fake AI provider standing in for Ollama/cloud (no network access
in this sandbox). This proves out:
  1. Read-only diagnostics now auto-run without approval (today's fix)
  2. A mutating action still requires explicit user approval
  3. The tool registry executes real, structured, OS-appropriate code
     (not shell strings) against this actual machine
"""
from modules.ai.base import AIProvider, HealthStatus, ProviderResponse, ToolCallRequest
from modules.chat_handler import ChatHandler
from modules.system_commands import SystemCommands


class ScriptedProvider(AIProvider):
    """A fake provider that returns pre-scripted responses instead of calling
    a real model. Lets us test the SURROUNDING architecture (tool gating,
    approval flow, execution, verification) independently of model quality."""

    name = "scripted-demo"
    is_paid = False
    source = "local"

    def __init__(self, script):
        self._script = list(script)

    def health_check(self):
        return HealthStatus(
            provider="scripted-demo", model="none", reachable=True,
            ready=True, status="ok", message="scripted provider always healthy",
        )

    def chat(self, messages, tools=None, system_prompt=None):
        if not self._script:
            return ProviderResponse(text="(script exhausted)", tool_calls=[])
        return self._script.pop(0)


def run_case(title, script, user_message, session_id):
    print(f"\n{'=' * 70}\n{title}\n{'=' * 70}")
    print(f"User: {user_message}")

    handler = ChatHandler()
    handler.set_system_commands(SystemCommands())
    handler.provider = ScriptedProvider(script)
    handler.openai = handler.provider

    result = handler.process_message(
        user_message=user_message,
        session_id=session_id,
        os_type="linux",
    )

    print(f"\nFull result dict:\n{result}")
    return result


if __name__ == "__main__":
    tool_call = ToolCallRequest(call_id="call_1", name="check_memory_usage", arguments={})
    script_1 = [
        ProviderResponse(text=None, tool_calls=[tool_call]),
        ProviderResponse(
            text="Your memory looks fine right now, nothing alarming.",
            tool_calls=[],
        ),
    ]
    run_case(
        "CASE 1: Read-only diagnostic (should run immediately, no approval gate)",
        script_1,
        "is my computer okay memory-wise",
        session_id="demo-session-1",
    )

    tool_call_2 = ToolCallRequest(call_id="call_2", name="flush_dns_cache", arguments={})
    script_2 = [
        ProviderResponse(text=None, tool_calls=[tool_call_2]),
    ]
    run_case(
        "CASE 2: Mutating action (should STOP and ask approval, not run yet)",
        script_2,
        "flush my dns",
        session_id="demo-session-2",
    )

    # ---- Case 3: run two real actions, then ask "what have you done?" ----
    print(f"\n{'=' * 70}\nCASE 3: activity history — do two things, then ask what happened\n{'=' * 70}")

    handler3 = ChatHandler()
    handler3.set_system_commands(SystemCommands())
    session3 = "demo-session-3"

    # Step A: a read-only check (auto-runs)
    handler3.provider = ScriptedProvider([
        ProviderResponse(text=None, tool_calls=[ToolCallRequest(call_id="a1", name="check_disk_space", arguments={})]),
        ProviderResponse(text="Your disk space looks healthy.", tool_calls=[]),
    ])
    handler3.openai = handler3.provider
    print("User: how's my disk space")
    r = handler3.process_message(user_message="how's my disk space", session_id=session3, os_type="linux")
    print(f"Pingpal: {r.get('response') or r.get('message')}")

    # Step B: a mutating action + approval
    handler3.provider = ScriptedProvider([
        ProviderResponse(text=None, tool_calls=[ToolCallRequest(call_id="b1", name="flush_dns_cache", arguments={})]),
    ])
    handler3.openai = handler3.provider
    print("\nUser: flush my dns")
    r = handler3.process_message(user_message="flush my dns", session_id=session3, os_type="linux")
    print(f"Pingpal: {r.get('response') or r.get('message')}")

    handler3.provider = ScriptedProvider([
        ProviderResponse(text="Done — I've flushed your DNS cache.", tool_calls=[]),
    ])
    handler3.openai = handler3.provider
    print("\nUser: yes")
    r = handler3.process_message(user_message="yes", session_id=session3, os_type="linux")
    print(f"Pingpal: {r.get('response') or r.get('message')}")

    # Step C: ask what Pingpal has done - this exercises the new tool directly
    print("\nUser: what have you done to my computer so far?")
    history = handler3.tools.execute("get_activity_history", {"session_id": session3})
    print(f"Pingpal (via get_activity_history tool): \n{history.get('message')}")

    # ---- Case 4: a mutating action that should actually SUCCEED here, check inline undo hint ----
    print(f"\n{'=' * 70}\nCASE 4: successful mutating action shows undo hint inline\n{'=' * 70}")
    handler4 = ChatHandler()
    handler4.set_system_commands(SystemCommands())
    session4 = "demo-session-4"
    handler4.provider = ScriptedProvider([
        ProviderResponse(text=None, tool_calls=[ToolCallRequest(call_id="c1", name="clear_user_temp_files", arguments={})]),
    ])
    handler4.openai = handler4.provider
    print("User: clear my temp files")
    r = handler4.process_message(user_message="clear my temp files", session_id=session4, os_type="linux")
    print(f"Pingpal: {r.get('response') or r.get('message')}")

    handler4.provider = ScriptedProvider([ProviderResponse(text="Done.", tool_calls=[])])
    handler4.openai = handler4.provider
    print("\nUser: yes")
    r = handler4.process_message(user_message="yes", session_id=session4, os_type="linux")
    print(f"Pingpal: {r.get('response') or r.get('message')}")
