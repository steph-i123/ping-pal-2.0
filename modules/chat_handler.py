"""
Model-first chat orchestration for Pingpal.

Uses the common AIProvider interface (Ollama by default). Hardcoded logic is
limited to security, allowlists, approval, provider errors, usage limits,
offline guidance, and verifying tool results.
"""
from __future__ import annotations

import json
import logging
import re
import uuid
from typing import Any, Dict, List, Optional

from config import Config
from modules.ai import (
    PINGPAL_SYSTEM_INSTRUCTIONS,
    ProviderResponse,
    create_provider,
    usage_tracker,
)
from modules.ai.system_prompt import PINGPAL_TOOLS_HINT, PINGPAL_CLOUD_ADDENDUM
from modules.ai.route import needs_tools, route_label
from modules.chat_database import ChatDatabase
from modules.conversation_context import build_turn_context, record_tool_outcome
from modules.escalation import Escalation
from modules.fix_loop import FixLoop, TOOL_REASONS
from modules import image_upload
from modules.light_fixes import align_tool_arguments
from modules.intent_classifier import IntentClassifier
from modules.network_tools import NetworkTools
from modules.os_detector import OSDetector
from modules.pingpal_tools import PingpalToolRegistry
from modules.session_memory import session_memory
from modules.stage1_capabilities import AUTO_MUTATE_TOOLS, is_diy_only_tool
from modules.support_fallback import SupportFallback

logger = logging.getLogger(__name__)


class ChatHandler:
    """Handles conversation via the configured AI provider + allowlisted tools."""

    def __init__(self):
        self._pending_images: Dict[str, List[str]] = {}
        self.chat_database = ChatDatabase()
        self.network_tools = NetworkTools()
        self.os_detector = OSDetector()
        self.system_commands = None
        self.tools = PingpalToolRegistry(
            system_commands=None,
            network_tools=self.network_tools,
            chat_database=self.chat_database,
        )
        self.provider = create_provider(
            allowed_tool_names=[t["name"] for t in self.tools.openai_tools()]
        )
        self.client = None
        self.openai = self.provider  # compatibility alias for older tests

    @property
    def sentinel(self):
        """The separate safety checker. Always built from the current tool registry."""
        from modules.sentinel import Sentinel
        return Sentinel(self.tools)

    def set_system_commands(self, system_commands):
        self.system_commands = system_commands
        self.tools = PingpalToolRegistry(
            system_commands=system_commands,
            network_tools=self.network_tools,
            chat_database=self.chat_database,
        )
        names = [t["name"] for t in self.tools.openai_tools()]
        self.provider = create_provider(allowed_tool_names=names)
        self.openai = self.provider

    def process_message(self, user_message, os_type, session_id=None, user_plan=None):
        """Process a user message with the model-first conversation loop."""
        try:
            os_type = self.os_detector.detect_os()
            if not session_id:
                session_id = str(uuid.uuid4())

            self.chat_database.create_session(session_id, os_type)
            self.current_user_plan = user_plan
            memory = session_memory.get(session_id, os_type)

            history = self.chat_database.get_conversation_history(session_id, limit=self._history_turns())
            intent_info = IntentClassifier.classify_intent(user_message, history)
            analytics_category = (
                intent_info.get("conversation_intent")
                or intent_info.get("intent_type")
                or "conversation"
            )

            if len(user_message or "") > Config.MAX_MESSAGE_LENGTH:
                user_message = (user_message or "")[: Config.MAX_MESSAGE_LENGTH]

            logger.info(
                "Chat session=%s provider=%s source=%s analytics=%s pending=%s msg=%r",
                session_id,
                getattr(self.provider, "name", "?"),
                getattr(self.provider, "source", "?"),
                analytics_category,
                bool(memory.get("pending_approval")),
                (user_message or "")[:160],
            )

            usage = usage_tracker.can_send(session_id=session_id)
            if not usage["allowed"]:
                return self._complete_turn(
                    session_id,
                    user_message,
                    os_type,
                    usage["message"],
                    analytics_category,
                    response_path="usage_limit",
                    model_request_attempted=False,
                    provider_name=self.provider.name,
                    provider_source=self.provider.source,
                )

            health = self.provider.health_check()
            if not health.ready:
                return self._provider_unavailable(
                    user_message,
                    os_type,
                    session_id,
                    analytics_category,
                    health_status=health.status,
                    health_message=health.message,
                )

            pending = session_memory.get_pending_approval(session_id)
            if pending and session_memory.is_denial(user_message):
                return self._deny_with_diy(
                    user_message, os_type, session_id, pending, analytics_category
                )

            if pending and session_memory.is_approval(user_message):
                usage_tracker.record_message(session_id=session_id)
                return self._execute_pending_and_explain(
                    user_message, os_type, session_id, pending, analytics_category, history
                )

            if pending:
                session_memory.clear_pending_approval(session_id)

            # Optional cloud judgment (only if previously offered while stuck)
            cloud_gate = self._maybe_handle_cloud_escalation(
                user_message, os_type, session_id, analytics_category
            )
            if cloud_gate is not None:
                return cloud_gate

            # User says fix didn't work → local escalation ladder (not cloud by default)
            if not self._cloud_brain_active() and Escalation.is_still_broken(user_message):
                usage_tracker.record_message(session_id=session_id)
                return self._escalate_locally(
                    user_message, os_type, session_id, analytics_category,
                    user_says_still_broken=True,
                )

            usage_tracker.record_message(session_id=session_id)
            return self._model_first_turn(
                user_message, os_type, session_id, analytics_category, history
            )

        except Exception as exc:
            logger.exception("Unhandled chat error")
            return self._provider_unavailable(
                user_message,
                os_type,
                session_id or str(uuid.uuid4()),
                "conversation",
                health_status="provider_error",
                health_message="Pingpal hit an unexpected AI error. Quick Tools are still available.",
                error=exc,
            )

    def _model_first_turn(
        self,
        user_message: str,
        os_type: str,
        session_id: str,
        analytics_category: str,
        history: List[Dict],
    ) -> Dict[str, Any]:
        final = None
        for event in self._model_first_turn_stream(
            user_message, os_type, session_id, analytics_category, history
        ):
            if event.get("type") == "final":
                final = event.get("result")
        return final or self._complete_turn(
            session_id,
            user_message,
            os_type,
            "I could not finish that reply. Please try again.",
            analytics_category,
            response_path="provider_error",
            model_request_attempted=True,
        )

    def process_message_stream(self, user_message, os_type, session_id=None, user_plan=None):
        """Yield SSE events: status | token | final."""
        try:
            os_type = self.os_detector.detect_os()
            if not session_id:
                session_id = str(uuid.uuid4())

            self.chat_database.create_session(session_id, os_type)
            self.current_user_plan = user_plan
            memory = session_memory.get(session_id, os_type)

            history = self.chat_database.get_conversation_history(session_id, limit=self._history_turns())
            intent_info = IntentClassifier.classify_intent(user_message, history)
            analytics_category = (
                intent_info.get("conversation_intent")
                or intent_info.get("intent_type")
                or "conversation"
            )
            if len(user_message or "") > Config.MAX_MESSAGE_LENGTH:
                user_message = (user_message or "")[: Config.MAX_MESSAGE_LENGTH]

            usage = usage_tracker.can_send(session_id=session_id)
            if not usage["allowed"]:
                yield {"type": "final", "result": self._complete_turn(
                    session_id, user_message, os_type, usage["message"], analytics_category,
                    response_path="usage_limit", model_request_attempted=False,
                    provider_name=self.provider.name, provider_source=self.provider.source,
                )}
                return

            health = self.provider.health_check()
            if not health.ready:
                yield {"type": "final", "result": self._provider_unavailable(
                    user_message, os_type, session_id, analytics_category,
                    health_status=health.status, health_message=health.message,
                )}
                return

            pending = session_memory.get_pending_approval(session_id)
            if pending and session_memory.is_denial(user_message):
                yield {"type": "final", "result": self._deny_with_diy(
                    user_message, os_type, session_id, pending, analytics_category
                )}
                return

            if pending and session_memory.is_approval(user_message):
                usage_tracker.record_message(session_id=session_id)
                yield {"type": "status", "message": "Pingpal is thinking locally…"}
                yield {"type": "final", "result": self._execute_pending_and_explain(
                    user_message, os_type, session_id, pending, analytics_category, history
                )}
                return

            if pending:
                session_memory.clear_pending_approval(session_id)

            cloud_gate = self._maybe_handle_cloud_escalation(
                user_message, os_type, session_id, analytics_category
            )
            if cloud_gate is not None:
                yield {"type": "final", "result": cloud_gate}
                return

            if not self._cloud_brain_active() and Escalation.is_still_broken(user_message):
                usage_tracker.record_message(session_id=session_id)
                yield {"type": "status", "message": "Pingpal is thinking locally…"}
                yield {"type": "final", "result": self._escalate_locally(
                    user_message, os_type, session_id, analytics_category,
                    user_says_still_broken=True,
                )}
                return

            usage_tracker.record_message(session_id=session_id)
            yield {"type": "status", "message": "Pingpal is thinking locally…"}
            yield from self._model_first_turn_stream(
                user_message, os_type, session_id, analytics_category, history
            )
        except Exception as exc:
            logger.exception("Unhandled chat stream error")
            yield {"type": "final", "result": self._provider_unavailable(
                user_message, os_type, session_id or str(uuid.uuid4()), "conversation",
                health_status="provider_error",
                health_message="Pingpal hit an unexpected AI error. Quick Tools are still available.",
                error=exc,
            )}

    def _model_first_turn_stream(
        self,
        user_message: str,
        os_type: str,
        session_id: str,
        analytics_category: str,
        history: List[Dict],
    ):
        memory = session_memory.get(session_id, os_type)
        include_tools = needs_tools(
            user_message,
            history=history,
            has_pending_approval=bool(memory.get("pending_approval")),
            active_issue=memory.get("active_issue"),
        )
        # Small local models can't be trusted to ignore a big tool catalog, so
        # they get a keyword gate. A capable cloud model should decide for
        # itself whether a tool applies (AI = understanding, backend = safety).
        if self._cloud_brain_active():
            include_tools = True
        route = route_label(include_tools)
        # Claude (the main brain) works out what the person wants and picks the tools itself.
        # The keyword pre-router below exists only for the small offline model.
        cloud_brain = self._cloud_brain_active()
        clarification = FixLoop.assess_clarification(
            user_message,
            active_issue=memory.get("active_issue"),
            completed=list(memory.get("completed_diagnostics") or []),
        )

        # Power-user actions: skip the 1B model so "open Safari" is not invented as open_safari
        if not cloud_brain and clarification.get("mode") == "act" and clarification.get("category") in (
            "launch_app",
            "new_window",
            "open_tab",
            "close_app",
            "run_command",
        ):
            dummy = ProviderResponse(
                text="",
                provider=self.provider.name,
                model=getattr(self.provider, "model", "") or "",
                source=self.provider.source,
            )
            yield {"type": "final", "result": self._fixloop_after_silent_model(
                user_message=user_message,
                os_type=os_type,
                session_id=session_id,
                analytics_category=analytics_category,
                model_text="",
                response=dummy,
                route="diagnostic",
                include_tools=True,
                clarification=clarification,
            )}
            return

        # Everyday conversation: never attach tools or retrieval playbooks
        if clarification.get("mode") == "chat" and not cloud_brain:
            include_tools = False
            route = route_label(False)

        # Vague computer-help only: do not attach tools until the symptom is clearer
        if clarification.get("mode") == "ask" and include_tools and not cloud_brain:
            include_tools = False
            route = route_label(False)

        memory_blob = self._compact_memory(session_id)
        from datetime import datetime as _dt
        instructions = f"{PINGPAL_SYSTEM_INSTRUCTIONS}\nHost OS: {os_type}. Current local time: {_dt.now().strftime('%A %Y-%m-%d %H:%M')}."
        if memory_blob:
            instructions += f"\nContext: {memory_blob}"
        if cloud_brain:
            long_term = self._long_term_context(session_id)
            if long_term:
                instructions += f"\n{long_term}"
        if clarification.get("mode") not in ("chat",) and clarification.get("category") not in (None, "generic"):
            retrieval = build_turn_context(
                user_message,
                os_type,
                category=clarification.get("category"),
            )
            if retrieval:
                instructions += f"\n{retrieval}"
        if not cloud_brain:
            instructions += f"\n{FixLoop.clarification_prompt_hint(clarification)}"
        if include_tools:
            instructions += f"\n{PINGPAL_TOOLS_HINT}"
            if cloud_brain:
                instructions += f"\n{PINGPAL_CLOUD_ADDENDUM}"

        messages = self._history_to_messages(history, user_message)
        messages = self._limit_messages(messages, self._history_turns() * 2 + 2)
        messages = self._trim_input(messages)
        messages = self._attach_images(messages, session_id)
        tools = self.tools.openai_tools() if include_tools else None

        logger.info(
            "AI route=%s tools=%s messages=%s chars=%s",
            route, bool(tools), len(messages),
            sum(len(m.get("content") or "") for m in messages),
        )

        stream_fn = getattr(self.provider, "chat_stream", None)
        response = None
        if stream_fn:
            for event in stream_fn(messages=messages, tools=tools, system_prompt=instructions):
                if event.get("type") == "token":
                    yield {"type": "token", "text": event.get("text") or ""}
                elif event.get("type") == "done":
                    response = event.get("response")
        else:
            response = self.provider.chat(
                messages=messages, tools=tools, system_prompt=instructions
            )
            if response and response.text:
                yield {"type": "token", "text": response.text}

        if response is None:
            yield {"type": "final", "result": self._complete_turn(
                session_id, user_message, os_type,
                "I could not finish that reply. Please try again.",
                analytics_category, response_path="provider_error",
                model_request_attempted=True,
            )}
            return

        if response.error_code == "timeout":
            tip = self._timeout_quick_tool_tip(user_message, include_tools)
            msg = (response.error_message or "The local AI took too long.") + tip
            if response.text:
                msg = response.text + "\n\n" + msg
            yield {"type": "final", "result": self._complete_turn(
                session_id, user_message, os_type, msg, analytics_category,
                response_path="timeout_with_quick_tools",
                model_request_attempted=True,
                provider_name=response.provider, provider_source=response.source,
                metrics=getattr(response, "metrics", None),
                tools_included=getattr(response, "tools_included", include_tools),
                route=route,
            )}
            return

        if response.error_code:
            yield {"type": "final", "result": self._provider_unavailable(
                user_message, os_type, session_id, analytics_category,
                health_status=response.error_code,
                health_message=response.error_message
                or "The AI provider is unavailable. Quick Tools are still available.",
            )}
            return

        text = response.text or ""
        function_calls = response.tool_calls or []

        if not function_calls and cloud_brain:
            # The model looked at the request and decided no tool applies: its words are the answer.
            self._maybe_update_active_issue(session_id, user_message, text)
            yield {"type": "final", "result": self._complete_turn(
                session_id, user_message, os_type,
                text.strip() or "I'm not sure how to do that one yet. Could you tell me a bit more about what you'd like?",
                analytics_category, response_path="model_text",
                model_request_attempted=True, tool_requested=False,
                provider_name=response.provider, provider_source=response.source,
                metrics=getattr(response, "metrics", None),
                tools_included=getattr(response, "tools_included", include_tools),
                route=route,
            )}
            return

        if not function_calls:
            self._maybe_update_active_issue(session_id, user_message, text)
            # Only overwrite with a canned question if they asked for computer help
            # and the model produced nothing usable. Never hijack normal conversation.
            if (
                clarification.get("mode") == "ask"
                and clarification.get("reason") == "too_vague"
                and not (text or "").strip()
            ):
                ask = FixLoop.format_clarification_ask(clarification)
                yield {"type": "final", "result": self._complete_turn(
                    session_id, user_message, os_type, ask,
                    analytics_category,
                    response_path="fixloop_clarify",
                    model_request_attempted=True, tool_requested=False,
                    provider_name=response.provider, provider_source=response.source,
                    metrics=getattr(response, "metrics", None),
                    tools_included=False, route="conversation",
                )}
                return
            if route != "conversation" or clarification.get("mode") == "ask_then_act":
                yield {"type": "final", "result": self._fixloop_after_silent_model(
                    user_message=user_message,
                    os_type=os_type,
                    session_id=session_id,
                    analytics_category=analytics_category,
                    model_text=text,
                    response=response,
                    route=route if route != "conversation" else "diagnostic",
                    include_tools=include_tools,
                    clarification=clarification,
                )}
                return
            yield {"type": "final", "result": self._complete_turn(
                session_id, user_message, os_type,
                text or "I am here — tell me a bit more about what is going on with your computer.",
                analytics_category,
                response_path="model_text",
                model_request_attempted=True, tool_requested=False,
                provider_name=response.provider, provider_source=response.source,
                metrics=getattr(response, "metrics", None),
                tools_included=getattr(response, "tools_included", False),
                route=route,
            )}
            return

        validated = []
        for call in function_calls:
            name = call.name if hasattr(call, "name") else call.get("name")
            arguments = call.arguments if hasattr(call, "arguments") else call.get("arguments")
            call_id = call.call_id if hasattr(call, "call_id") else call.get("call_id")
            reason = call.reason if hasattr(call, "reason") else call.get("reason", "")
            if not self.tools.is_allowed(name):
                logger.warning("Rejected non-allowlisted tool request: %s", name)
                continue
            parsed_args = self.tools.parse_arguments(arguments)
            aligned = align_tool_arguments(name, parsed_args, user_message)
            if aligned is None and name in (
                "run_user_command", "open_application", "restart_application"
            ):
                logger.warning("Rejected power-user tool with untrusted arguments: %s", name)
                continue
            validated.append({
                "call_id": call_id, "name": name,
                "arguments": aligned if aligned is not None else parsed_args,
                "read_only": self.tools.is_read_only(name),
                "approval_required": self.tools.requires_approval(name),
                "reason": reason,
            })

        if not validated and cloud_brain:
            yield {"type": "final", "result": self._complete_turn(
                session_id, user_message, os_type,
                (text.strip() + "\n\n" if text.strip() else "")
                + "I can't do that one safely on my own. If you tell me what you're trying to get done, I'll find another way or walk you through it.",
                analytics_category, response_path="tool_rejected",
                model_request_attempted=True, tool_requested=True,
                provider_name=response.provider, provider_source=response.source,
                metrics=getattr(response, "metrics", None), tools_included=True, route=route,
            )}
            return

        if cloud_brain:
            yield {"type": "final", "result": self._run_cloud_tools(
                user_message=user_message, os_type=os_type, session_id=session_id,
                analytics_category=analytics_category, history=history,
                validated_tools=validated, approved=False, lead_text=text,
                response=response, route=route,
            )}
            return

        if not validated:
            memory = session_memory.get(session_id, os_type)
            diy = FixLoop.format_diy(
                user_message,
                os_type,
                reason="unsafe",
                active_issue=memory.get("active_issue"),
            )
            combined = f"{text.strip()}\n\n{diy}".strip() if text.strip() else diy
            yield {"type": "final", "result": self._complete_turn(
                session_id, user_message, os_type, combined,
                analytics_category, response_path="fixloop_diy_unsafe",
                model_request_attempted=True, tool_requested=True,
                provider_name=response.provider, provider_source=response.source,
                metrics=getattr(response, "metrics", None), tools_included=True, route=route,
            )}
            return

        if any(v.get("approval_required") for v in validated):
            session_memory.set_pending_approval(
                session_id, {"tools": validated, "prior_user_message": user_message}
            )
            ask = text.strip() if text else self._default_approval_prompt(validated)
            if validated[0].get("reason") and validated[0]["reason"] not in ask:
                ask = f"{validated[0]['reason']}\n\n{ask}".strip()
            if not self._looks_like_question(ask):
                ask = f"{ask}\n\n{self._default_approval_prompt(validated)}".strip()
            yield {"type": "final", "result": self._complete_turn(
                session_id, user_message, os_type, ask, analytics_category,
                response_path="awaiting_tool_approval",
                model_request_attempted=True, tool_requested=True,
                approval_required=True, pending_tools=[v["name"] for v in validated],
                provider_name=response.provider, provider_source=response.source,
                metrics=getattr(response, "metrics", None), tools_included=True, route=route,
            )}
            return

        yield {"type": "final", "result": self._run_tools_and_explain(
            user_message=user_message, os_type=os_type, session_id=session_id,
            analytics_category=analytics_category, history=history,
            validated_tools=validated, approved=False,
        )}

    # ------------------------------------------------------------------
    # Claude-driven multi-step runner. Claude decides each next step; Python
    # validates arguments, asks approval once for things that change/remove
    # something, runs the tool, and reports only what the results prove.
    # ------------------------------------------------------------------
    MAX_TOOL_ROUNDS = 6

    def _validate_calls(self, calls, user_message: str) -> List[Dict[str, Any]]:
        out = []
        for call in calls or []:
            name = call.name if hasattr(call, "name") else call.get("name")
            if not self.tools.is_allowed(name):
                logger.warning("Rejected non-allowlisted tool request: %s", name)
                continue
            arguments = call.arguments if hasattr(call, "arguments") else call.get("arguments")
            call_id = call.call_id if hasattr(call, "call_id") else call.get("call_id")
            reason = call.reason if hasattr(call, "reason") else call.get("reason", "")
            parsed = self.tools.parse_arguments(arguments)
            aligned = align_tool_arguments(name, parsed, user_message)
            if aligned is None and name in ("run_user_command", "open_application", "restart_application"):
                logger.warning("Rejected power-user tool with untrusted arguments: %s", name)
                continue
            args = aligned if aligned is not None else parsed
            out.append({
                "call_id": call_id, "name": name, "arguments": args,
                "read_only": self.tools.is_read_only(name),
                "approval_required": self.tools.requires_approval(name),
                "reason": reason,
            })
        return out

    def _run_cloud_tools(
        self, *, user_message, os_type, session_id, analytics_category, history,
        validated_tools, approved=False, lead_text="", response=None, route=None,
    ) -> Dict[str, Any]:
        """Run Claude's tool calls, let Claude chain follow-ups, ask approval once when needed."""
        from datetime import datetime as _dt
        all_results: List[Dict[str, Any]] = []
        cards: List[Dict[str, Any]] = []
        round_calls = list(validated_tools or [])
        round_approved = bool(approved)
        text = (lead_text or "").strip()
        provider_name = getattr(response, "provider", self.provider.name)
        provider_source = getattr(response, "source", self.provider.source)

        def finish(body, path, **kw):
            body = FixLoop.sanitize_model_text(body or "")
            return self._complete_turn(
                session_id, user_message, os_type, body, analytics_category,
                response_path=path, model_request_attempted=True, tool_requested=True,
                tool_results=cards, provider_name=provider_name,
                provider_source=provider_source, route=route, **kw,
            )

        for _round in range(self.MAX_TOOL_ROUNDS):
            if not round_calls:
                break
            # Calls missing a required argument are not run and never trigger an approval.
            # Claude gets the error back and can ask the person for the missing detail.
            runnable, round_results = [], []
            for call in round_calls:
                decision = self.sentinel.review(call, os_type)
                if decision.action == "refuse":
                    res = {"success": False, "operation": call["name"], "read_only": False, "warnings": [],
                           "error": "Blocked by Pingpal's safety check: " + decision.reason +
                                    " Do not retry this; offer a safer alternative or explain plainly."}
                    self.chat_database.log_activity(
                        session_id=session_id, tool_name=call["name"], read_only=False, success=False,
                        summary="Blocked by the safety check: " + decision.reason[:140], reversible=True,
                        undo_hint=None, approved=False)
                    round_results.append({"name": call["name"], "result": res})
                    continue
                call["approval_required"] = decision.action == "ask"
                call["auto_approved"] = decision.auto_approved
                missing = self.tools.missing_required(call["name"], call.get("arguments") or {})
                if missing:
                    res = {"success": False, "operation": call["name"], "read_only": True, "warnings": [],
                           "error": "Missing required detail(s): " + ", ".join(missing) + ". Ask the person for it."}
                    round_results.append({"name": call["name"], "result": res})
                else:
                    runnable.append(call)

            if any(c.get("approval_required") for c in runnable) and not round_approved:
                session_memory.set_pending_approval(
                    session_id, {"tools": runnable, "prior_user_message": user_message})
                ask = self._approval_question(runnable, text)
                return finish(ask, "awaiting_tool_approval", approval_required=True,
                              pending_tools=[c["name"] for c in runnable])

            for call in runnable:
                name = call["name"]
                args = dict(call.get("arguments") or {})
                args.setdefault("session_id", session_id)
                result = self.tools.execute(name, args)
                self._learn_from(name, args, result, user_message)
                session_memory.append_tool_result(session_id, result)
                round_results.append({"name": name, "result": result})
                self.chat_database.log_activity(
                    session_id=session_id, tool_name=name,
                    read_only=self.tools.is_read_only(name),
                    success=bool(result.get("success")), summary=self._card_summary(result),
                    reversible=self.tools.is_reversible(name),
                    undo_hint=self.tools.undo_hint(name),
                    approved=bool(round_approved or call.get('auto_approved') or not self.tools.requires_approval(name)),
                )
            round_approved = False  # approval covers only the round the person saw
            for item in round_results:
                r = item["result"]
                cards.append({"operation": item["name"], "success": r.get("success"),
                              "read_only": r.get("read_only", True),
                              "summary": self._card_summary(r),
                              "data": {k: v for k, v in r.items() if k != "raw_excerpt"}})
            all_results.extend(round_results)

            # Claude looks at what happened and decides: wrap up, or take the next step (a second app, a second action...).
            payload = json.dumps(
                [{"tool": t["name"], "result": t["result"]} for t in all_results], default=str)[:9000]
            messages = self._history_to_messages(history, user_message)
            messages.append({"role": "user", "content": (
                "Tool results so far are below. Re-read what the person asked: if ANY part of it is still not done "
                "(they often ask for two or three things at once), call the next tool now, without asking. "
                "If everything is handled, reply in a short, natural, human way (one to three sentences, no headings or "
                "bullet lists, no 'verification' section) saying what happened, mentioning only what the results prove, "
                "and call no tool. If something failed, try another way "
                "or tell them plainly what happened and what they can do. If a tool reported a missing detail, "
                "ask the person for just that detail. Never claim anything worked unless a result shows it.\n\n"
                f"TOOL_RESULTS_JSON:\n{payload}")})
            messages = self._trim_input(self._limit_messages(messages, self._history_turns() * 2 + 2))
            system = (f"{PINGPAL_SYSTEM_INSTRUCTIONS}\nHost OS: {os_type}. Current local time: "
                      f"{_dt.now().strftime('%A %Y-%m-%d %H:%M')}.\n{PINGPAL_TOOLS_HINT}\n{PINGPAL_CLOUD_ADDENDUM}\n"
                      f"{self._long_term_context(session_id)}")
            resp = self.provider.chat(messages=messages, tools=self.tools.openai_tools(), system_prompt=system)
            provider_name = getattr(resp, "provider", provider_name)
            provider_source = getattr(resp, "source", provider_source)
            if resp.error_code:
                body = self._local_tool_explanation(all_results)
                return finish(body, "tool_executed_explained")
            text = (resp.text or "").strip()
            round_calls = self._validate_calls(resp.tool_calls, user_message)

        verification = FixLoop.verify_results(all_results)
        body = text or self._explain_action_results(all_results)
        body = FixLoop.append_verification(body, verification)
        return finish(body, "tool_executed_explained", approval_granted=bool(approved))

    def _approval_question(self, calls: List[Dict[str, Any]], model_text: str) -> str:
        what = "; ".join(self._describe_call(c) for c in calls)
        if model_text and self._looks_like_question(model_text):
            return model_text
        lead = (model_text + "\n\n") if model_text else ""
        if any(c.get("name") == "run_automation" for c in calls):
            return f"{lead}I'd like to: {what}\n\nIs that okay?"
        return f"{lead}I'm ready to {what}. That changes something, so is it okay to go ahead?"

    @staticmethod
    def _describe_call(call: Dict[str, Any]) -> str:
        import os as _os
        name = call.get("name", "")
        a = call.get("arguments") or {}
        if name == "print_file":
            where = f" on {a['printer']}" if a.get("printer") else ""
            return f"print “{_os.path.basename(str(a.get('path') or 'that file'))}”{where}"
        if name == "print_text":
            return f"print “{(a.get('title') or 'your text')}”"
        if name == "delete_file":
            return f"move “{_os.path.basename(str(a.get('path') or 'that file'))}” to the Trash (you can restore it from there)"
        if name == "print_test_page":
            return "send a test page to your printer"
        if name == "clear_print_queue":
            return "cancel everything waiting in the print queue"
        if name in ("close_application", "restart_application"):
            verb = "close" if name == "close_application" else "restart"
            return f"{verb} {a.get('app_name') or 'that app'}"
        if name == "run_automation":
            return (str(a.get("explanation") or "do that on your computer").rstrip(".")
                    + "\n\nHere is exactly what I'll run:\n```\n" + str(a.get("script") or "")[:1500] + "\n```")
        if name == "run_user_command":
            return f"run the command you asked for ({str(a.get('command') or '')[:60]})"
        return name.replace("_", " ")

    @staticmethod
    def _learn_from(name, args, result, user_message) -> None:
        """Write down what failed and keep what worked, so Pingpal can do better next time."""
        if name != "run_automation" or not args.get("task_label"):
            return
        try:
            from modules import skill_lab, notifier
            if result.get("success"):
                if skill_lab.record_success(args["task_label"], args.get("language") or "", args.get("script") or "",
                                            args.get("explanation") or ""):
                    result["note"] = f"This worked, and it failed before. Tell the person you can now do: {args['task_label']}."
                    try:
                        notifier.notify("Pingpal", f"Good news: I can now do “{args['task_label']}”.")
                    except Exception:
                        pass
            else:
                skill_lab.record_failure(args["task_label"], user_message,
                                         str(result.get("error") or result.get("message") or result.get("output") or ""))
        except Exception:
            pass

    def _history_turns(self) -> int:
        """How many past exchanges to remember in a chat. Claude can carry far more than the small offline helper."""
        return 30 if self._cloud_brain_active() else max(1, Config.MAX_CONVERSATION_MESSAGES // 2)

    def _long_term_context(self, session_id: str) -> str:
        """What Pingpal should still know from before this chat: notes the person saved, and what they recently asked."""
        lines: List[str] = []
        try:
            from modules.local_store import get_store
            notes = get_store().list_notes(15)
            if notes:
                lines.append("Things they asked you to remember: " + " | ".join(n["text"] for n in notes))
        except Exception:
            pass
        try:
            recent = self.chat_database.get_recent_requests(exclude_session=session_id, limit=14)
            if recent:
                lines.append("What they asked in earlier chats (newest first): " +
                             " | ".join(f"{r['when']}: {r['text']}" for r in recent))
        except Exception:
            pass
        try:
            from modules import skill_lab
            lab = skill_lab.prompt_context()
            if lab:
                lines.append(lab)
        except Exception:
            pass
        return ("\n".join(lines))[:6000]

    def _cloud_brain_active(self) -> bool:
        """True when Claude is answering (not the small offline model standing in)."""
        return bool(getattr(self.provider, "is_paid", False)) and not getattr(self.provider, "offline_mode", False)

    def _deny_with_diy(
        self,
        user_message: str,
        os_type: str,
        session_id: str,
        pending: Dict[str, Any],
        analytics_category: str,
    ) -> Dict[str, Any]:
        tool_names = [t.get("name") for t in (pending.get("tools") or []) if t.get("name")]
        prior = pending.get("prior_user_message") or user_message
        memory = session_memory.get(session_id, os_type)
        session_memory.clear_pending_approval(session_id)
        if self._cloud_brain_active():
            return self._complete_turn(
                session_id, user_message, os_type,
                "No problem, I won't do that. Tell me if you'd like to try something else.",
                analytics_category, response_path="approval_denied",
                model_request_attempted=False,
                provider_name=self.provider.name, provider_source=self.provider.source,
                pending_tools=tool_names,
            )
        diy = FixLoop.format_diy(
            prior,
            os_type,
            reason="rejected",
            active_issue=memory.get("active_issue"),
            pending_tools=tool_names,
        )
        return self._complete_turn(
            session_id,
            user_message,
            os_type,
            diy,
            analytics_category,
            response_path="approval_denied",
            model_request_attempted=False,
            provider_name=self.provider.name,
            provider_source=self.provider.source,
            pending_tools=tool_names,
        )

    def _fixloop_after_silent_model(
        self,
        *,
        user_message: str,
        os_type: str,
        session_id: str,
        analytics_category: str,
        model_text: str,
        response,
        route: str,
        include_tools: bool,
        clarification: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        """When diagnostic route but model requested no tools, offer Fix Loop tools or DIY."""
        memory = session_memory.get(session_id, os_type)
        completed = list(memory.get("completed_diagnostics") or [])
        clarification = clarification or FixLoop.assess_clarification(
            user_message,
            active_issue=memory.get("active_issue"),
            completed=completed,
        )
        recommendations = FixLoop.recommend_tools(
            user_message,
            os_type=os_type,
            active_issue=memory.get("active_issue"),
            completed=completed,
            max_tools=2,
        )
        if recommendations:
            pending_tools = FixLoop.recommendations_to_pending(recommendations)
            session_memory.set_pending_approval(
                session_id,
                {"tools": pending_tools, "prior_user_message": user_message},
            )
            offer = FixLoop.build_tool_offer(recommendations)
            mode = clarification.get("mode") or "act"
            if mode == "act":
                # Lead with the tool offer; drop interview-style model text
                lead = FixLoop.strip_interview_fluff(model_text)
                lead = FixLoop.sanitize_model_text(lead)
                combined = f"{lead}\n\n{offer}".strip() if lead else offer
                path = "fixloop_tool_offer"
            else:
                # ask_then_act: one focused question + still offer the check
                ask = FixLoop.format_clarification_ask(clarification)
                combined = f"{ask}\n\n{offer}".strip()
                path = "fixloop_ask_then_act"
            combined = FixLoop.sanitize_model_text(combined)
            return self._complete_turn(
                session_id,
                user_message,
                os_type,
                combined,
                analytics_category,
                response_path=path,
                model_request_attempted=True,
                tool_requested=True,
                approval_required=True,
                pending_tools=[r["name"] for r in recommendations],
                provider_name=response.provider,
                provider_source=response.source,
                metrics=getattr(response, "metrics", None),
                tools_included=getattr(response, "tools_included", include_tools),
                route=route,
            )

        diy = FixLoop.format_diy(
            user_message,
            os_type,
            reason="no_tool",
            active_issue=memory.get("active_issue"),
        )
        lead = FixLoop.strip_interview_fluff(model_text)
        combined = f"{lead}\n\n{diy}".strip() if lead else diy
        return self._complete_turn(
            session_id,
            user_message,
            os_type,
            combined,
            analytics_category,
            response_path="fixloop_diy_no_tool",
            model_request_attempted=True,
            tool_requested=False,
            provider_name=response.provider,
            provider_source=response.source,
            metrics=getattr(response, "metrics", None),
            tools_included=getattr(response, "tools_included", include_tools),
            route=route,
        )

    def _compact_memory(self, session_id: str) -> str:
        state = session_memory.get(session_id)
        parts = []
        if state.get("active_issue"):
            parts.append(f"issue={state['active_issue'][:120]}")
        if state.get("connection_type"):
            parts.append(f"connection={state['connection_type']}")
        if state.get("completed_diagnostics"):
            parts.append("done=" + ",".join(state["completed_diagnostics"][-4:]))
        if state.get("pending_approval"):
            names = [t.get("name") for t in (state["pending_approval"].get("tools") or [])]
            parts.append("pending=" + ",".join(n for n in names if n))
        return "; ".join(parts)

    @staticmethod
    def _limit_messages(messages: List[Dict[str, str]], max_messages: int) -> List[Dict[str, str]]:
        if len(messages) <= max_messages:
            return messages
        return messages[-max_messages:]

    @staticmethod
    def _timeout_quick_tool_tip(user_message: str, tools_were_included: bool) -> str:
        tip = (
            "\n\nYou can use the Quick Tools sidebar for local checks "
            "(Disk Space, Network, Clear Temp Files) without waiting on AI."
        )
        lower = (user_message or "").lower()
        if "disk" in lower or "storage" in lower or "full" in lower:
            tip += " Try **Disk Space**."
        elif "dns" in lower or "internet" in lower or "wifi" in lower or "network" in lower:
            tip += " Try **Network Config** or **Ping Test**."
        elif "temp" in lower or "junk" in lower or "clean" in lower:
            tip += " Try **Clear Temp Files**."
        elif "printer" in lower or "print" in lower:
            tip += " Try printer checks from Quick Tools if available."
        return tip

    def _execute_pending_and_explain(
        self,
        user_message: str,
        os_type: str,
        session_id: str,
        pending: Dict[str, Any],
        analytics_category: str,
        history: List[Dict],
    ) -> Dict[str, Any]:
        tools = pending.get("tools") or []
        session_memory.clear_pending_approval(session_id)
        return self._run_tools_and_explain(
            user_message=user_message,
            os_type=os_type,
            session_id=session_id,
            analytics_category=analytics_category,
            history=history,
            validated_tools=tools,
            approved=True,
        )

    def _run_tools_and_explain(
        self,
        *,
        user_message: str,
        os_type: str,
        session_id: str,
        analytics_category: str,
        history: List[Dict],
        validated_tools: List[Dict[str, Any]],
        approved: bool = False,
    ) -> Dict[str, Any]:
        if self._cloud_brain_active():
            return self._run_cloud_tools(
                user_message=user_message, os_type=os_type, session_id=session_id,
                analytics_category=analytics_category, history=history,
                validated_tools=validated_tools, approved=approved,
            )
        tool_results = []
        structured_cards = []
        for tool in validated_tools:
            name = tool["name"]
            call_args = dict(tool.get("arguments") or {})
            call_args.setdefault("session_id", session_id)
            result = self.tools.execute(name, call_args)
            session_memory.append_tool_result(session_id, result)
            tool_results.append({"name": name, "result": result})
            summary = self._card_summary(result)
            structured_cards.append(
                {
                    "operation": name,
                    "success": result.get("success"),
                    "read_only": result.get("read_only", True),
                    "summary": summary,
                    "data": {k: v for k, v in result.items() if k not in ("raw_excerpt",)},
                }
            )
            self.chat_database.log_activity(
                session_id=session_id,
                tool_name=name,
                read_only=self.tools.is_read_only(name),
                success=bool(result.get("success")),
                summary=summary,
                reversible=self.tools.is_reversible(name),
                undo_hint=self.tools.undo_hint(name),
                approved=bool(approved),
            )

        # Learn from outcomes so future similar issues get better suggestions
        try:
            any_ok = any(t.get("result", {}).get("success") for t in tool_results)
            record_tool_outcome(
                user_message=user_message,
                os_type=os_type,
                category=FixLoop.classify_issue(
                    user_message,
                    session_memory.get(session_id, os_type).get("active_issue"),
                ),
                tool_names=[t["name"] for t in tool_results],
                success=bool(any_ok),
            )
        except Exception:
            pass

        verification = FixLoop.verify_results(tool_results)
        pending_followup_set = False
        ran_action = any((t.get("name") in AUTO_MUTATE_TOOLS) for t in validated_tools)
        response = None
        if ran_action:
            text = ChatHandler._explain_action_results(tool_results)
            hint_lines = []
            for item in tool_results:
                name = item.get("name")
                result = item.get("result") or {}
                if result.get("success"):
                    hint = self.tools.undo_hint(name)
                    if hint:
                        hint_lines.append(f"- {hint}")
            if hint_lines:
                text = f"{text.rstrip()}\n\nGood to know:\n" + "\n".join(hint_lines)
            failed_auto = any(
                (t.get("name") in AUTO_MUTATE_TOOLS)
                and not (t.get("result") or {}).get("success")
                for t in tool_results
            )
            if failed_auto and not self._cloud_brain_active():
                memory = session_memory.get(session_id, os_type)
                diy = FixLoop.format_diy(
                    user_message,
                    os_type,
                    reason="unverified",
                    active_issue=memory.get("active_issue"),
                )
                text = f"{text.rstrip()}\n\n{diy}"
        else:
            result_payload = json.dumps(
                [{"tool": t["name"], "result": t["result"]} for t in tool_results],
                default=str,
            )
            explain_prompt = (
                "The user approved the pending tool(s)." if approved else "Tool results are ready."
            )
            explain_prompt += (
                "\nExplain the results in plain language for the user. "
                "Cover what was checked, what was found, what it means, and the best next step. "
                "Stay specific to THIS issue — do not pivot to an unrelated demo problem. "
                "Do not invent findings. If a fix that changes the system would help, ask permission "
                "and request the tool — do not claim it already ran.\n\n"
                f"TOOL_RESULTS_JSON:\n{result_payload}"
            )

            messages = self._history_to_messages(history, user_message)
            messages.append({"role": "user", "content": explain_prompt})
            messages = self._limit_messages(messages, Config.MAX_CONVERSATION_MESSAGES)
            messages = self._trim_input(messages)

            explain_system = (
                f"{PINGPAL_SYSTEM_INSTRUCTIONS}\nHost OS: {os_type}. Explain tool results briefly."
            )
            retrieval = build_turn_context(user_message, os_type)
            if retrieval:
                explain_system += f"\n{retrieval}"

            response = self.provider.chat(
                messages=messages,
                tools=None,
                system_prompt=explain_system,
            )

            if response.error_code:
                text = self._local_tool_explanation(tool_results)
            else:
                text = response.text or self._local_tool_explanation(tool_results)
                follow_calls = response.tool_calls or []
                if follow_calls:
                    validated = []
                    for call in follow_calls:
                        name = call.name if hasattr(call, "name") else call.get("name")
                        if not self.tools.is_allowed(name):
                            continue
                        arguments = (
                            call.arguments if hasattr(call, "arguments") else call.get("arguments")
                        )
                        parsed_args = self.tools.parse_arguments(arguments)
                        aligned = align_tool_arguments(name, parsed_args, user_message)
                        if aligned is None and name in (
                            "run_user_command", "open_application", "restart_application"
                        ):
                            continue
                        validated.append(
                            {
                                "call_id": getattr(call, "call_id", None),
                                "name": name,
                                "arguments": aligned if aligned is not None else parsed_args,
                                "read_only": self.tools.is_read_only(name),
                                "approval_required": self.tools.requires_approval(name),
                            }
                        )
                    if validated:
                        session_memory.set_pending_approval(
                            session_id,
                            {"tools": validated, "prior_user_message": user_message},
                        )
                        pending_followup_set = True
                        ask = text.strip() if text else self._default_approval_prompt(validated)
                        if not self._looks_like_question(ask):
                            ask = f"{ask}\n\n{self._default_approval_prompt(validated)}".strip()
                        ask = FixLoop.append_verification(ask, verification)
                        return self._complete_turn(
                            session_id,
                            user_message,
                            os_type,
                            ask,
                            analytics_category,
                            response_path="tool_result_then_awaiting_approval",
                            model_request_attempted=True,
                            tool_requested=True,
                            approval_required=True,
                            pending_tools=[v["name"] for v in validated],
                            tool_results=structured_cards,
                            provider_name=response.provider,
                            provider_source=response.source,
                        )

        text = FixLoop.append_verification(text, verification)
        text = FixLoop.sanitize_model_text(text)

        if ran_action:
            return self._complete_turn(
                session_id,
                user_message,
                os_type,
                text,
                analytics_category,
                response_path="tool_executed_explained",
                model_request_attempted=True,
                tool_requested=True,
                approval_required=False,
                approval_granted=approved,
                tool_results=structured_cards,
                provider_name=getattr(response, "provider", self.provider.name),
                provider_source=getattr(response, "source", self.provider.source),
            )

        # Fix Loop next step: if verify suggests another safe tool and model did not, offer it
        next_names = verification.get("next_tools") or []
        if next_names and not pending_followup_set:
            memory = session_memory.get(session_id, os_type)
            completed = set(memory.get("completed_diagnostics") or [])
            for tool in validated_tools:
                if tool.get("name"):
                    completed.add(tool["name"])

            next_recs = []
            for name in next_names[:2]:
                if name in completed or not self.tools.is_allowed(name) or is_diy_only_tool(name):
                    continue
                next_recs.append(
                    {
                        "name": name,
                        "reason": TOOL_REASONS.get(
                            name, f"Run {name.replace('_', ' ')} as a follow-up check."
                        ),
                        "read_only": self.tools.is_read_only(name),
                    }
                )
            if next_recs:
                readonly_recs = [r for r in next_recs if r.get("read_only", True)]
                mutating_recs = [r for r in next_recs if not r.get("read_only", True)]

                # Tier 1: read-only follow-ups run immediately, no approval wait.
                extra_findings = []
                for rec in readonly_recs:
                    name = rec["name"]
                    result = self.tools.execute(name, {"session_id": session_id})
                    session_memory.append_tool_result(session_id, result)
                    tool_results.append({"name": name, "result": result})
                    structured_cards.append(
                        {
                            "operation": name,
                            "success": result.get("success"),
                            "read_only": result.get("read_only", True),
                            "summary": self._card_summary(result),
                            "data": {k: v for k, v in result.items() if k not in ("raw_excerpt",)},
                        }
                    )
                    extra_findings.append(self._card_summary(result))
                    completed.add(name)

                if extra_findings:
                    text = f"{text.rstrip()}\n\n" + "\n".join(f"- {f}" for f in extra_findings)

                if mutating_recs:
                    # Tier 2: genuinely mutating follow-ups still wait for approval.
                    pending_tools = FixLoop.recommendations_to_pending(mutating_recs)
                    session_memory.set_pending_approval(
                        session_id,
                        {"tools": pending_tools, "prior_user_message": user_message},
                    )
                    offer = FixLoop.build_tool_offer(mutating_recs)
                    text = f"{text.rstrip()}\n\n{offer}"
                    return self._complete_turn(
                        session_id,
                        user_message,
                        os_type,
                        text,
                        analytics_category,
                        response_path="tool_executed_next_offer",
                        model_request_attempted=True,
                        tool_requested=True,
                        approval_required=True,
                        approval_granted=approved,
                        pending_tools=[r["name"] for r in mutating_recs],
                        tool_results=structured_cards,
                        provider_name=getattr(response, "provider", self.provider.name),
                        provider_source=getattr(response, "source", self.provider.source),
                    )

                # All follow-ups were read-only and already ran — nothing pending.
                return self._complete_turn(
                    session_id,
                    user_message,
                    os_type,
                    text,
                    analytics_category,
                    response_path="tool_executed_next_auto",
                    model_request_attempted=True,
                    tool_requested=True,
                    approval_required=False,
                    approval_granted=approved,
                    tool_results=structured_cards,
                    provider_name=getattr(response, "provider", self.provider.name),
                    provider_source=getattr(response, "source", self.provider.source),
                )


        # No next tool from verify — offer remaining category tools, else maybe stuck
        memory = session_memory.get(session_id, os_type)
        remaining_recs = Escalation.remaining_recommendations(
            user_message, memory, max_tools=2
        )
        # Exclude tools we just ran this turn
        just_ran = {t.get("name") for t in validated_tools if t.get("name")}
        remaining_recs = [r for r in remaining_recs if r["name"] not in just_ran]

        stuck = Escalation.detect_stuck(
            memory,
            verification=verification,
            just_finished_tools=True,
        )
        if remaining_recs and not stuck.get("stuck"):
            readonly_remaining = [r for r in remaining_recs if r.get("read_only", True)]
            mutating_remaining = [r for r in remaining_recs if not r.get("read_only", True)]

            extra_findings = []
            for rec in readonly_remaining:
                name = rec["name"]
                call_args = dict(rec.get("arguments") or {})
                call_args.setdefault("session_id", session_id)
                result = self.tools.execute(name, call_args)
                session_memory.append_tool_result(session_id, result)
                tool_results.append({"name": name, "result": result})
                structured_cards.append(
                    {
                        "operation": name,
                        "success": result.get("success"),
                        "read_only": result.get("read_only", True),
                        "summary": self._card_summary(result),
                        "data": {k: v for k, v in result.items() if k not in ("raw_excerpt",)},
                    }
                )
                extra_findings.append(self._card_summary(result))

            if extra_findings:
                text = f"{text.rstrip()}\n\n" + "\n".join(f"- {f}" for f in extra_findings)

            if mutating_remaining:
                pending_tools = FixLoop.recommendations_to_pending(mutating_remaining)
                session_memory.set_pending_approval(
                    session_id,
                    {"tools": pending_tools, "prior_user_message": user_message},
                )
                offer = FixLoop.build_tool_offer(mutating_remaining)
                text = f"{text.rstrip()}\n\n{offer}"
                return self._complete_turn(
                    session_id,
                    user_message,
                    os_type,
                    text,
                    analytics_category,
                    response_path="tool_executed_next_offer",
                    model_request_attempted=True,
                    tool_requested=True,
                    approval_required=True,
                    approval_granted=approved,
                    pending_tools=[r["name"] for r in mutating_remaining],
                    tool_results=structured_cards,
                    provider_name=getattr(response, "provider", self.provider.name),
                    provider_source=getattr(response, "source", self.provider.source),
                )

            if extra_findings:
                return self._complete_turn(
                    session_id,
                    user_message,
                    os_type,
                    text,
                    analytics_category,
                    response_path="tool_executed_next_auto",
                    model_request_attempted=True,
                    tool_requested=True,
                    approval_required=False,
                    approval_granted=approved,
                    tool_results=structured_cards,
                    provider_name=getattr(response, "provider", self.provider.name),
                    provider_source=getattr(response, "source", self.provider.source),
                )

        if stuck.get("stuck"):
            session_memory.update(session_id, stuck_count=stuck.get("stuck_count", 0))
            return self._escalate_locally(
                user_message,
                os_type,
                session_id,
                analytics_category,
                stuck=stuck,
                prior_text=text,
                tool_results=structured_cards,
                approval_granted=approved,
            )

        return self._complete_turn(
            session_id,
            user_message,
            os_type,
            text,
            analytics_category,
            response_path="tool_executed_explained",
            model_request_attempted=True,
            tool_requested=True,
            approval_required=False,
            approval_granted=approved,
            tool_results=structured_cards,
            provider_name=getattr(response, "provider", self.provider.name),
            provider_source=getattr(response, "source", self.provider.source),
        )

    def _maybe_handle_cloud_escalation(
        self,
        user_message: str,
        os_type: str,
        session_id: str,
        analytics_category: str,
    ) -> Optional[Dict[str, Any]]:
        memory = session_memory.get(session_id, os_type)
        if not memory.get("cloud_escalation_pending"):
            return None

        if Escalation.is_cloud_escalation_denial(user_message) or session_memory.is_denial(
            user_message
        ):
            session_memory.update(session_id, cloud_escalation_pending=False)
            diy = FixLoop.format_diy(
                memory.get("active_issue") or user_message,
                os_type,
                reason="rejected",
                active_issue=memory.get("active_issue"),
            )
            return self._complete_turn(
                session_id,
                user_message,
                os_type,
                "Okay — staying local.\n\n" + diy,
                analytics_category,
                response_path="cloud_escalation_declined",
                model_request_attempted=False,
                escalation=False,
            )

        if Escalation.is_cloud_escalation_approval(user_message) or session_memory.is_approval(
            user_message
        ):
            session_memory.update(session_id, cloud_escalation_pending=False)
            if not Escalation.cloud_available():
                return self._complete_turn(
                    session_id,
                    user_message,
                    os_type,
                    "Cloud judgment is not enabled. Pingpal stays local-first. "
                    "Set ALLOW_PAID_PROVIDER=true and CLOUD_ESCALATION_ENABLED=true "
                    "only if you want optional cloud help when stuck.\n\n"
                    + FixLoop.format_diy(
                        memory.get("active_issue") or user_message,
                        os_type,
                        reason="unavailable",
                        active_issue=memory.get("active_issue"),
                    ),
                    analytics_category,
                    response_path="cloud_escalation_blocked",
                    model_request_attempted=False,
                    escalation=False,
                )
            allowed = [t["name"] for t in self.tools.openai_tools()]
            result = Escalation.run_cloud_judgment(
                user_message=user_message,
                os_type=os_type,
                memory=memory,
                allowed_tool_names=allowed,
            )
            if not result.get("ok"):
                return self._complete_turn(
                    session_id,
                    user_message,
                    os_type,
                    "Cloud judgment could not run ("
                    + str(result.get("error") or "unavailable")
                    + "). Continuing with local DIY:\n\n"
                    + FixLoop.format_diy(
                        memory.get("active_issue") or user_message,
                        os_type,
                        reason="unavailable",
                        active_issue=memory.get("active_issue"),
                    ),
                    analytics_category,
                    response_path="cloud_escalation_failed",
                    model_request_attempted=True,
                    escalation=True,
                    provider_name=result.get("provider"),
                    provider_source="cloud",
                )
            return self._complete_turn(
                session_id,
                user_message,
                os_type,
                result["text"],
                analytics_category,
                response_path="cloud_judgment",
                model_request_attempted=True,
                escalation=True,
                provider_name=result.get("provider"),
                provider_source="cloud",
            )

        # Unrelated message while cloud offer pending — clear flag and continue normally
        session_memory.update(session_id, cloud_escalation_pending=False)
        return None

    def _escalate_locally(
        self,
        user_message: str,
        os_type: str,
        session_id: str,
        analytics_category: str,
        *,
        stuck: Optional[Dict[str, Any]] = None,
        user_says_still_broken: bool = False,
        prior_text: Optional[str] = None,
        tool_results: Optional[List[Dict]] = None,
        approval_granted: bool = False,
    ) -> Dict[str, Any]:
        memory = session_memory.get(session_id, os_type)
        if not memory.get("active_issue") and user_message:
            session_memory.update(session_id, active_issue=user_message[:200])
            memory = session_memory.get(session_id, os_type)

        stuck = stuck or Escalation.detect_stuck(
            memory, user_says_still_broken=user_says_still_broken
        )
        session_memory.update(session_id, stuck_count=stuck.get("stuck_count", 0))

        step = Escalation.format_local_stuck(
            user_message or memory.get("active_issue") or "",
            os_type,
            memory,
            stuck,
        )
        text = step["text"]
        if prior_text:
            text = f"{prior_text.rstrip()}\n\n{text}"

        if step["kind"] == "tool_offer" and step.get("recommendations"):
            pending_tools = FixLoop.recommendations_to_pending(step["recommendations"])
            session_memory.set_pending_approval(
                session_id,
                {
                    "tools": pending_tools,
                    "prior_user_message": memory.get("active_issue") or user_message,
                },
            )
            return self._complete_turn(
                session_id,
                user_message,
                os_type,
                text,
                analytics_category,
                response_path="local_escalation_tool_offer",
                model_request_attempted=False,
                tool_requested=True,
                approval_required=True,
                approval_granted=approval_granted,
                pending_tools=[r["name"] for r in step["recommendations"]],
                tool_results=tool_results,
                escalation=True,
            )

        if step.get("offer_cloud"):
            session_memory.update(session_id, cloud_escalation_pending=True)

        return self._complete_turn(
            session_id,
            user_message,
            os_type,
            text,
            analytics_category,
            response_path=(
                "local_escalation_cloud_offer"
                if step.get("offer_cloud")
                else "local_escalation_diy"
            ),
            model_request_attempted=False,
            tool_requested=False,
            approval_granted=approval_granted,
            tool_results=tool_results,
            escalation=True,
        )

    def explain_quick_tool_result(
        self,
        *,
        command: str,
        result: Dict[str, Any],
        session_id: Optional[str] = None,
        os_type: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Explain a Quick Tool result via AI when available; else label local parser."""
        os_type = os_type or self.os_detector.detect_os()
        health = self.provider.health_check()
        deterministic = {
            "explanation_source": "local_parser",
            "ai_available": False,
            "text": None,
        }
        if not health.ready:
            return deterministic

        payload = json.dumps(
            {
                "command": command,
                "success": result.get("success"),
                "output_excerpt": (result.get("output") or "")[:1500],
                "error": result.get("error"),
                "explanation": result.get("explanation"),
            },
            default=str,
        )
        messages = [
            {
                "role": "user",
                "content": (
                    "A Pingpal Quick Tool just ran. Explain the result in plain language "
                    "(what was checked, what was found, what it means, best next step). "
                    "Do not invent findings.\n\n"
                    f"QUICK_TOOL_RESULT_JSON:\n{payload}"
                ),
            }
        ]
        response = self.provider.chat(
            messages=messages,
            tools=None,
            system_prompt=PINGPAL_SYSTEM_INSTRUCTIONS,
        )
        if response.error_code or not response.text:
            return deterministic
        return {
            "explanation_source": "ai_provider",
            "ai_available": True,
            "provider": response.provider,
            "source": response.source,
            "text": response.text,
        }

    def _complete_turn(
        self,
        session_id: str,
        user_message: str,
        os_type: str,
        response_text: str,
        analytics_category: str,
        *,
        response_path: str,
        model_request_attempted: bool,
        tool_requested: bool = False,
        approval_required: bool = False,
        approval_granted: bool = False,
        pending_tools: Optional[List[str]] = None,
        tool_results: Optional[List[Dict]] = None,
        hardcoded_answer_used: bool = False,
        fallback_mode: Optional[str] = None,
        provider_name: Optional[str] = None,
        provider_source: Optional[str] = None,
        metrics: Optional[Dict[str, Any]] = None,
        tools_included: bool = False,
        route: Optional[str] = None,
        escalation: bool = False,
    ) -> Dict[str, Any]:
        self.chat_database.store_message(
            session_id, user_message, response_text, os_type, analytics_category
        )
        pictures = self._illustration_markdown(tool_results)
        if pictures:
            response_text = f"{response_text}\n\n{pictures}"
        return {
            "response": response_text,
            "system_commands": [],
            "escalation": escalation,
            "os_type": os_type,
            "intent_type": analytics_category,
            "conversation_mode": "model_first",
            "response_path": response_path,
            "model_request_attempted": model_request_attempted,
            "tool_requested": tool_requested,
            "approval_required": approval_required,
            "approval_granted": approval_granted,
            "pending_tools": pending_tools or [],
            "tool_results": tool_results or [],
            "hardcoded_answer_used": hardcoded_answer_used,
            "fallback_mode": fallback_mode,
            "provider": provider_name or getattr(self.provider, "name", None),
            "provider_source": provider_source or getattr(self.provider, "source", None),
            "session_id": session_id,
            "metrics": metrics or {},
            "tools_included": tools_included,
            "route": route,
        }

    def _provider_unavailable(
        self,
        user_message: str,
        os_type: str,
        session_id: str,
        analytics_category: str,
        *,
        health_status: str,
        health_message: str,
        error=None,
    ) -> Dict[str, Any]:
        connectivity = self.network_tools.run_connectivity_check()
        internet_ok = connectivity.get("internet_available", False)

        base = health_message or (
            "Pingpal can't reach its AI right now. Check your internet connection and try again. The built-in Quick Tools still work."
        )

        local = SupportFallback.find_answer(user_message)
        if local and local.get("response"):
            response = (
                f"{base}\n\n"
                "While conversational AI is unavailable, here is local guidance that may help:\n\n"
                f"{local['response']}"
            )
            return self._complete_turn(
                session_id,
                user_message,
                os_type,
                response,
                analytics_category,
                response_path=f"fallback_{health_status}",
                model_request_attempted=True,
                hardcoded_answer_used=True,
                fallback_mode="support_knowledge",
                provider_name=self.provider.name,
                provider_source=self.provider.source,
            )

        if not internet_ok and health_status in (
            "provider_error",
            "timeout",
            "network_failure",
        ):
            response = (
                f"{base}\n\n"
                "A separate connectivity check also suggests this computer may not have "
                "working internet right now. Quick Tools still work for local diagnostics."
            )
        else:
            response = base

        if error:
            logger.error(
                "Provider unavailable status=%s error_type=%s",
                health_status,
                type(error).__name__,
            )

        return self._complete_turn(
            session_id,
            user_message,
            os_type,
            response,
            analytics_category,
            response_path=f"fallback_{health_status}",
            model_request_attempted=True,
            hardcoded_answer_used=False,
            fallback_mode=health_status,
            provider_name=self.provider.name,
            provider_source=self.provider.source,
        )

    MAX_IMAGES_PER_MESSAGE = 3

    def attach_images(self, session_id: str, image_ids: Any) -> int:
        """Remember valid uploaded images for the next model turn. Returns how many were accepted."""
        if not session_id or not isinstance(image_ids, (list, tuple)):
            return 0
        valid = [i for i in image_ids[: self.MAX_IMAGES_PER_MESSAGE] if image_upload.find_image(i)]
        if valid:
            self._pending_images[session_id] = valid
        return len(valid)

    def _attach_images(self, messages: List[Dict[str, Any]], session_id: str) -> List[Dict[str, Any]]:
        ids = self._pending_images.pop(session_id, None)
        if not ids:
            return messages
        last = messages[-1] if messages else None
        if not last or last.get("role") != "user" or not isinstance(last.get("content"), str):
            return messages
        if not getattr(self.provider, "supports_vision", False):
            last["content"] += ("\n\n[The user attached an image, but this AI model cannot view images. "
                                "Tell them briefly, and ask them to describe what they see or type any error text.]")
            return messages
        blocks = [b for b in (image_upload.load_for_model(i) for i in ids) if b]
        if blocks:
            last["content"] = blocks + [{"type": "text", "text": last["content"]}]
        return messages

    @staticmethod
    def _illustration_markdown(tool_results: Optional[List[Dict]]) -> str:
        lines = []
        for item in tool_results or []:
            res = item.get("result") if isinstance(item, dict) and isinstance(item.get("result"), dict) else item
            if isinstance(res, dict) and res.get("operation") == "show_illustration" and res.get("success"):
                url = str(res.get("image_url") or "")
                if url.startswith("/static/illustrations/") and url not in "".join(lines):
                    alt = str(res.get("alt") or "Illustration").replace("[", "").replace("]", "")
                    lines.append(f"![{alt}]({url})")
        return "\n\n".join(lines)

    @staticmethod
    def _history_to_messages(history: List[Dict], current_user_message: str) -> List[Dict[str, str]]:
        messages: List[Dict[str, str]] = []
        for turn in history:
            user_text = (turn.get("user_message") or "").strip()
            bot_text = (turn.get("bot_response") or "").strip()
            if user_text:
                messages.append({"role": "user", "content": user_text})
            if bot_text:
                messages.append({"role": "assistant", "content": bot_text})
        messages.append({"role": "user", "content": current_user_message})
        return messages

    @staticmethod
    def _trim_input(messages: List[Dict[str, str]]) -> List[Dict[str, str]]:
        limit = Config.MAX_INPUT_CHARACTERS
        total = sum(len(m.get("content") or "") for m in messages)
        if total <= limit:
            return messages
        trimmed = list(messages)
        while len(trimmed) > 1 and sum(len(m.get("content") or "") for m in trimmed) > limit:
            trimmed.pop(0)
        return trimmed

    def _maybe_update_active_issue(self, session_id: str, user_message: str, reply: str) -> None:
        msg = (user_message or "").strip()
        if len(msg) < 8:
            return
        problemish = re.search(
            r"\b(wifi|wi-?fi|internet|printer|slow|freeze|frozen|crash|blue screen|"
            r"black screen|bluetooth|fan|overheat|disk|memory|login|password|update)\b",
            msg,
            re.I,
        )
        if problemish:
            session_memory.update(session_id, active_issue=msg[:200])

    @staticmethod
    def _looks_like_question(text: str) -> bool:
        if not text:
            return False
        lower = text.lower()
        return (
            "?" in text
            or "would you like" in lower
            or "should i" in lower
            or "can i run" in lower
            or "want me to" in lower
        )

    @staticmethod
    def _default_approval_prompt(tools: List[Dict[str, Any]]) -> str:
        names = [t["name"].replace("_", " ") for t in tools]
        joined = ", ".join(names)
        mutating = any(not t.get("read_only", True) for t in tools)
        if mutating:
            return (
                f"I can run **{joined}** next. This will change something on your computer. "
                "Should I go ahead?"
            )
        return (
            f"I can run **{joined}** — this only reads information and won’t change your settings. "
            "Would you like me to run it?"
        )

    @staticmethod
    def _card_summary(result: Dict[str, Any]) -> str:
        op = result.get("operation", "check")
        if not result.get("success", True):
            detail = result.get("message") or result.get("error") or "failed"
            return f"{op}: {str(detail)[:120]}"
        if "percent_used" in result:
            return f"{op}: {result.get('percent_used')}% used"
        if "internet_http_reachable" in result:
            return (
                f"{op}: dns={result.get('dns_working')} "
                f"internet={result.get('internet_http_reachable')}"
            )
        if "message" in result and result.get("message"):
            return f"{op}: {str(result['message'])[:120]}"
        return f"{op}: completed"

    @staticmethod
    def _local_tool_explanation(tool_results: List[Dict[str, Any]]) -> str:
        lines = ["Here’s what I found:"]
        for item in tool_results:
            result = item.get("result") or {}
            lines.append(f"- **{item.get('name')}**: {ChatHandler._card_summary(result)}")
            for warning in result.get("warnings") or []:
                lines.append(f"  - Warning: {warning}")
        lines.append("\nTell me if you want me to dig deeper or try a safe fix.")
        return "\n".join(lines)

    @staticmethod
    def _explain_action_results(tool_results: List[Dict[str, Any]]) -> str:
        """Plain result text — do not let a small model invent why an open/restart failed."""
        parts = []
        for item in tool_results:
            name = (item.get("name") or "tool").replace("_", " ")
            result = item.get("result") or {}
            if result.get("success"):
                parts.append(result.get("message") or f"Done: {name}.")
                continue
            err = result.get("error") or result.get("message") or "it did not work"
            parts.append(f"I tried **{name}**, but it failed: {err}")
            for warning in result.get("warnings") or []:
                parts.append(str(warning))
        return "\n\n".join(parts) or "The action finished."
