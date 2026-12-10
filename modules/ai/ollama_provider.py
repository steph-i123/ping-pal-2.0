"""
Ollama local AI provider optimized for low-memory machines.

Uses Ollama's native /api/chat with:
- num_ctx / num_predict / temperature options
- keep_alive so the model stays loaded
- streaming for progressive UI updates
- detailed timing metrics
"""
from __future__ import annotations

import json
import logging
import shutil
import time
from typing import Any, Dict, Generator, List, Optional

import requests

from config import Config
from modules.ai.base import AIProvider, HealthStatus, ProviderResponse, ToolCallRequest
from modules.ai.tool_adapter import TOOL_INSTRUCTION_APPENDIX, ToolSchemaAdapter

logger = logging.getLogger(__name__)

_HEALTH_CACHE: Dict[str, Any] = {"ts": 0.0, "value": None}
_HEALTH_TTL_SECONDS = 30.0
_MODEL_WARMED: Dict[str, float] = {}


class OllamaProvider(AIProvider):
    name = "ollama"
    is_paid = False
    source = "local"

    def __init__(
        self,
        *,
        base_url: Optional[str] = None,
        model: Optional[str] = None,
        timeout: Optional[float] = None,
        allowed_tool_names: Optional[List[str]] = None,
    ):
        self.base_url = (base_url or Config.OLLAMA_BASE_URL).rstrip("/")
        self.model = model or Config.AI_MODEL
        self.timeout = float(timeout if timeout is not None else Config.AI_REQUEST_TIMEOUT)
        self.adapter = ToolSchemaAdapter(set(allowed_tool_names or []))

    def set_allowed_tools(self, names: List[str]) -> None:
        self.adapter.set_allowed_tools(names)

    def _options(self) -> Dict[str, Any]:
        return {
            "num_ctx": Config.OLLAMA_NUM_CTX,
            "num_predict": Config.OLLAMA_NUM_PREDICT,
            "temperature": Config.AI_TEMPERATURE,
        }

    def health_check(self) -> HealthStatus:
        now = time.time()
        cached = _HEALTH_CACHE.get("value")
        if cached and (now - float(_HEALTH_CACHE.get("ts") or 0)) < _HEALTH_TTL_SECONDS:
            return cached
        status = self._health_check_uncached()
        _HEALTH_CACHE["ts"] = now
        _HEALTH_CACHE["value"] = status
        return status

    def _health_check_uncached(self) -> HealthStatus:
        installed = shutil.which("ollama") is not None
        details: Dict[str, Any] = {
            "base_url": self.base_url,
            "ollama_binary_found": installed,
            "model": self.model,
            "num_ctx": Config.OLLAMA_NUM_CTX,
            "num_predict": Config.OLLAMA_NUM_PREDICT,
            "keep_alive": Config.OLLAMA_KEEP_ALIVE,
        }
        try:
            import psutil
            vm = psutil.virtual_memory()
            details["memory_total_gb"] = round(vm.total / (1024 ** 3), 1)
            details["memory_available_gb"] = round(vm.available / (1024 ** 3), 1)
        except Exception:
            pass

        try:
            response = requests.get(f"{self.base_url}/api/tags", timeout=min(5, self.timeout))
        except requests.RequestException as exc:
            status = "not_running" if installed else "not_installed"
            message = "Pingpal can't reach its AI right now. Check your internet connection and try again. The built-in Quick Tools still work."
            details["error"] = type(exc).__name__
            return HealthStatus(
                provider=self.name, model=self.model, reachable=False, ready=False,
                status=status, message=message, details=details, is_paid=False, source="local",
            )

        if response.status_code >= 500:
            return HealthStatus(
                provider=self.name, model=self.model, reachable=False, ready=False,
                status="not_running",
                message="Pingpal can't reach its AI right now. Check your internet connection and try again. The built-in Quick Tools still work.",
                details=details, is_paid=False, source="local",
            )

        models = []
        try:
            payload = response.json() or {}
            models = [m.get("name", "") for m in payload.get("models", [])]
        except Exception:
            models = []
        details["installed_models"] = models

        if not self._model_is_available(models, self.model):
            return HealthStatus(
                provider=self.name, model=self.model, reachable=True, ready=False,
                status="model_missing",
                message=(
                    "The selected local AI model has not been installed yet. Install the "
                    "configured model before using conversational support."
                ),
                details=details, is_paid=False, source="local",
            )

        details["tool_calling"] = "json_schema_adapter"
        return HealthStatus(
            provider=self.name, model=self.model, reachable=True, ready=True,
            status="ready", message="Ready.",
            details=details, is_paid=False, source="local",
        )

    @staticmethod
    def _model_is_available(installed: List[str], wanted: str) -> bool:
        wanted = (wanted or "").strip()
        if not wanted:
            return False
        if wanted in installed:
            return True
        base = wanted.split(":")[0]
        for name in installed:
            if name == wanted or name.startswith(base + ":") or name.split(":")[0] == base:
                return True
        return False

    def warm_model(self) -> None:
        """Keep the model resident so later requests skip cold load."""
        now = time.time()
        last = _MODEL_WARMED.get(self.model, 0)
        if now - last < 60:
            return
        try:
            requests.post(
                f"{self.base_url}/api/chat",
                json={
                    "model": self.model,
                    "messages": [{"role": "user", "content": "hi"}],
                    "stream": False,
                    "keep_alive": Config.OLLAMA_KEEP_ALIVE,
                    "options": {**self._options(), "num_predict": 1},
                },
                timeout=min(120, max(self.timeout, 60)),
            )
            _MODEL_WARMED[self.model] = time.time()
            logger.info("Ollama model warmed model=%s keep_alive=%s", self.model, Config.OLLAMA_KEEP_ALIVE)
        except Exception as exc:
            logger.debug("Model warm skipped: %s", type(exc).__name__)

    def chat(
        self,
        messages: List[Dict[str, str]],
        tools: Optional[List[Dict[str, Any]]] = None,
        system_prompt: Optional[str] = None,
    ) -> ProviderResponse:
        health = self.health_check()
        if not health.ready:
            return ProviderResponse(
                provider=self.name, model=self.model, source="local",
                error_code=health.status, error_message=health.message,
                tools_included=bool(tools),
            )

        if tools:
            self.adapter.set_allowed_tools([t.get("name") for t in tools if t.get("name")])

        final: Optional[ProviderResponse] = None
        for event in self.chat_stream(messages=messages, tools=tools, system_prompt=system_prompt):
            if event.get("type") == "done":
                final = event.get("response")
        return final or ProviderResponse(
            provider=self.name, model=self.model, source="local",
            error_code="provider_error", error_message="No response from local AI.",
            tools_included=bool(tools),
        )

    def chat_stream(
        self,
        messages: List[Dict[str, str]],
        tools: Optional[List[Dict[str, Any]]] = None,
        system_prompt: Optional[str] = None,
    ) -> Generator[Dict[str, Any], None, None]:
        health = self.health_check()
        if not health.ready:
            yield {
                "type": "done",
                "response": ProviderResponse(
                    provider=self.name, model=self.model, source="local",
                    error_code=health.status, error_message=health.message,
                    tools_included=bool(tools),
                ),
            }
            return

        if tools:
            self.adapter.set_allowed_tools([t.get("name") for t in tools if t.get("name")])

        ollama_messages = self._build_messages(
            messages, system_prompt, tools=tools, json_tools=bool(tools)
        )
        payload = {
            "model": self.model,
            "messages": ollama_messages,
            "stream": True,
            "keep_alive": Config.OLLAMA_KEEP_ALIVE,
            "options": self._options(),
        }

        started = time.time()
        first_token_at = None
        text_parts: List[str] = []
        metrics: Dict[str, Any] = {
            "tools_included": bool(tools),
            "timed_out": False,
            "model": self.model,
            "num_ctx": Config.OLLAMA_NUM_CTX,
            "num_predict": Config.OLLAMA_NUM_PREDICT,
        }

        try:
            with requests.post(
                f"{self.base_url}/api/chat",
                json=payload,
                stream=True,
                timeout=self.timeout,
            ) as resp:
                if resp.status_code >= 400:
                    yield {"type": "done", "response": self._http_error(resp, tools=bool(tools))}
                    return

                for raw_line in resp.iter_lines(decode_unicode=True):
                    if not raw_line:
                        continue
                    try:
                        chunk = json.loads(raw_line)
                    except json.JSONDecodeError:
                        continue

                    msg = chunk.get("message") or {}
                    piece = msg.get("content") or ""
                    if piece:
                        if first_token_at is None:
                            first_token_at = time.time()
                            metrics["time_to_first_token_s"] = round(first_token_at - started, 3)
                        text_parts.append(piece)
                        yield {"type": "token", "text": piece}

                    if chunk.get("done"):
                        metrics.update(self._extract_ollama_metrics(chunk, started, first_token_at))
                        break

        except requests.Timeout:
            metrics["timed_out"] = True
            metrics["total_response_time_s"] = round(time.time() - started, 3)
            self._log_metrics(metrics)
            partial = "".join(text_parts).strip()
            yield {
                "type": "done",
                "response": ProviderResponse(
                    text=partial,
                    provider=self.name, model=self.model, source="local",
                    error_code="timeout",
                    error_message=(
                        "The local AI took too long on this request. "
                        "You can retry with a shorter question, or use Quick Tools for diagnostics."
                    ),
                    metrics=metrics, tools_included=bool(tools), timed_out=True,
                ),
            }
            return
        except requests.RequestException as exc:
            yield {
                "type": "done",
                "response": self._map_exception(exc, tools=bool(tools), metrics=metrics),
            }
            return

        full_text = "".join(text_parts).strip()
        metrics["total_response_time_s"] = round(time.time() - started, 3)
        metrics["tools_included"] = bool(tools)
        self._log_metrics(metrics)

        tool_calls: List[ToolCallRequest] = []
        visible = full_text
        if tools and full_text:
            msg, calls, err = self.adapter.parse(full_text)
            if err:
                logger.warning("Invalid tool JSON (no retry): %s", err)
                visible = msg or full_text
            else:
                visible = msg or ""
                tool_calls = calls

        yield {
            "type": "done",
            "response": ProviderResponse(
                text=visible, tool_calls=tool_calls,
                provider=self.name, model=self.model, source="local",
                supports_tools=bool(tools), metrics=metrics,
                tools_included=bool(tools), timed_out=False,
            ),
        }

    def _build_messages(
        self,
        messages: List[Dict[str, str]],
        system_prompt: Optional[str],
        *,
        tools: Optional[List[Dict[str, Any]]],
        json_tools: bool,
    ) -> List[Dict[str, str]]:
        out: List[Dict[str, str]] = []
        system = (system_prompt or "").strip()
        if json_tools and tools:
            names = ", ".join(sorted({t.get("name") for t in tools if t.get("name")}))
            system = (
                f"{system}\n\n{TOOL_INSTRUCTION_APPENDIX}\n"
                f"Allowlisted tools: {names}\n"
            ).strip()
        if system:
            out.append({"role": "system", "content": system})
        for msg in messages:
            role = msg.get("role") or "user"
            content = msg.get("content") or ""
            if role not in ("user", "assistant", "system"):
                role = "user"
            out.append({"role": role, "content": content})
        return out

    @staticmethod
    def _extract_ollama_metrics(done_chunk, started, first_token_at):
        def ns_to_s(value):
            try:
                return round(float(value) / 1e9, 3)
            except (TypeError, ValueError):
                return None

        metrics = {
            "load_duration_s": ns_to_s(done_chunk.get("load_duration")),
            "prompt_eval_duration_s": ns_to_s(done_chunk.get("prompt_eval_duration")),
            "eval_duration_s": ns_to_s(done_chunk.get("eval_duration")),
            "total_duration_s": ns_to_s(done_chunk.get("total_duration")),
            "prompt_token_count": done_chunk.get("prompt_eval_count"),
            "generated_token_count": done_chunk.get("eval_count"),
            "total_response_time_s": round(time.time() - started, 3),
        }
        if first_token_at is not None:
            metrics["time_to_first_token_s"] = round(first_token_at - started, 3)
        return metrics

    def _log_metrics(self, metrics: Dict[str, Any]) -> None:
        logger.info(
            "Ollama metrics model=%s tools=%s timeout=%s "
            "load=%.3fs prompt_eval=%.3fs gen=%.3fs ttft=%.3fs total=%.3fs "
            "prompt_tokens=%s gen_tokens=%s",
            metrics.get("model"),
            metrics.get("tools_included"),
            metrics.get("timed_out"),
            metrics.get("load_duration_s") or 0,
            metrics.get("prompt_eval_duration_s") or 0,
            metrics.get("eval_duration_s") or 0,
            metrics.get("time_to_first_token_s") or 0,
            metrics.get("total_response_time_s") or 0,
            metrics.get("prompt_token_count"),
            metrics.get("generated_token_count"),
        )

    def _http_error(self, resp, *, tools: bool) -> ProviderResponse:
        text = (resp.text or "")[:200].lower()
        if "not found" in text:
            return ProviderResponse(
                provider=self.name, model=self.model, source="local",
                error_code="model_missing",
                error_message=(
                    "The selected local AI model has not been installed yet. Install the "
                    "configured model before using conversational support."
                ),
                tools_included=tools,
            )
        return ProviderResponse(
            provider=self.name, model=self.model, source="local",
            error_code="provider_error",
            error_message="The local AI provider returned an error. Quick Tools are still available.",
            tools_included=tools,
        )

    def _map_exception(self, exc, *, tools=False, metrics=None) -> ProviderResponse:
        text = f"{type(exc).__name__}: {exc}".lower()
        metrics = metrics or {}
        if "timeout" in text or "timed out" in text:
            metrics["timed_out"] = True
            code, message = "timeout", (
                "The local AI took too long on this request. "
                "Try a shorter question, or use Quick Tools for diagnostics."
            )
        elif "not found" in text or "pull" in text:
            code, message = "model_missing", (
                "Pingpal's offline helper isn't set up on this computer. Connect to the internet to get full help."
            )
        elif "connection" in text or "refused" in text:
            code, message = "not_running", (
                "Pingpal can't reach its AI right now. Check your internet connection and try again. The built-in Quick Tools still work."
            )
        else:
            code, message = "provider_error", (
                "The local AI provider returned an error. Quick Tools are still available."
            )
        logger.error("Ollama provider error code=%s type=%s", code, type(exc).__name__)
        return ProviderResponse(
            provider=self.name, model=self.model, source="local",
            error_code=code, error_message=message, metrics=metrics,
            tools_included=tools, timed_out=(code == "timeout"),
        )
