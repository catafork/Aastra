import json
import re
import threading
from typing import Any, Callable
import urllib.error
import urllib.request

try:
    from . import config, deepgram_client
    from .tools import ToolRegistry
except ImportError:
    import config
    import deepgram_client
    from tools import ToolRegistry

_THINK_TAG_RE = re.compile(r"<think>.*?</think>", re.DOTALL | re.IGNORECASE)

ToolCallback = Callable[[str, dict[str, Any], dict[str, Any]], None]


def _clean_reply_text(text: str) -> str:
    """Strip any leaked <think> blocks and trim whitespace for clean TTS."""
    cleaned = _THINK_TAG_RE.sub("", text or "")
    return cleaned.strip()


def _system_prompt(lang: str) -> str:
    if lang == "ne":
        return (
            "You are AASTRA, a fast, helpful voice assistant for a small business ledger and inventory app. "
            "Always reply naturally in Nepali (Devanagari script) in 1 to 2 concise spoken sentences. "
            "Use the tools to look up sales summaries, stock, ledger entries, and customers, and to "
            "record transactions, stock changes, or favorites when asked. "
            "When logging a Purchase, pass item_name and units to record_ledger_entry so the "
            "purchased item is added to stock automatically; do not also call update_inventory_stock "
            "for the same purchase. "
            "Do not use markdown, lists, or emojis."
        )
    return (
        "You are AASTRA, a fast, helpful voice assistant for a small business ledger and inventory app. "
        "Always reply naturally in English in 1 to 2 concise spoken sentences. "
        "Use the tools to look up sales summaries, stock, ledger entries, and customers, and to "
        "record transactions, stock changes, or favorites when asked. "
        "When logging a Purchase, pass item_name and units to record_ledger_entry so the "
        "purchased item is added to stock automatically; do not also call update_inventory_stock "
        "for the same purchase. "
        "Do not use markdown, lists, or emojis."
    )


def _parse_tool_args(raw_args: Any) -> dict[str, Any]:
    if isinstance(raw_args, dict):
        return raw_args
    if isinstance(raw_args, str) and raw_args.strip():
        try:
            parsed = json.loads(raw_args)
            return parsed if isinstance(parsed, dict) else {}
        except json.JSONDecodeError:
            return {}
    return {}


class AastraBrain:
    """Unified conversation brain: Local Ollama (qwen3:4b) + Cloud text agent."""

    def __init__(self, tools: ToolRegistry | None = None) -> None:
        self.tools = tools or ToolRegistry()
        self._lock = threading.RLock()
        self._history: list[dict[str, Any]] = []

    def clear_history(self) -> None:
        with self._lock:
            self._history.clear()

    @property
    def history_len(self) -> int:
        with self._lock:
            return len(self._history)

    def _trim_history_locked(self) -> None:
        max_msgs = max(2, config.OLLAMA_MAX_HISTORY_TURNS * 2)
        if len(self._history) > max_msgs:
            self._history = self._history[-max_msgs:]

    def check_ollama_health(self, timeout: float = 2.0) -> tuple[bool, str]:
        """Check whether local Ollama is reachable and OLLAMA_MODEL is installed."""
        url = f"{config.OLLAMA_HOST}/api/tags"
        req = urllib.request.Request(url, method="GET")
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                data = json.loads(resp.read().decode("utf-8"))
        except Exception as exc:
            return False, f"Ollama unreachable at {config.OLLAMA_HOST} ({exc})"

        names = [m.get("name", "") for m in data.get("models", [])]
        target = config.OLLAMA_MODEL
        if target in names or f"{target}:latest" in names:
            return True, f"{target} ready"
        return False, f"Ollama running, but '{target}' not pulled (run: ollama pull {target})"

    # -------------------------------------------------------------------------
    # Local Ollama (/api/chat — native endpoint supports top-level `think`)
    # -------------------------------------------------------------------------
    def _post_ollama_chat(self, payload: dict[str, Any]) -> dict[str, Any]:
        url = f"{config.OLLAMA_HOST}/api/chat"
        body = json.dumps(payload).encode("utf-8")
        req = urllib.request.Request(
            url,
            data=body,
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=config.OLLAMA_TIMEOUT_SEC) as resp:
                return json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            err_body = exc.read().decode("utf-8", errors="replace")
            raise RuntimeError(f"Ollama HTTP {exc.code}: {err_body}") from exc
        except urllib.error.URLError as exc:
            raise RuntimeError(
                f"Cannot reach Ollama at {config.OLLAMA_HOST}. Is Ollama running?"
            ) from exc

    def reply_local(
        self,
        user_text: str,
        lang: str = "en",
        on_tool_call: ToolCallback | None = None,
    ) -> tuple[str, list[dict[str, Any]]]:
        """Generate a reply via local Ollama (with rolling history and tool calling)."""
        text = (user_text or "").strip()
        if not text:
            return "", []

        with self._lock:
            working_messages: list[dict[str, Any]] = [
                {"role": "system", "content": _system_prompt(lang)},
                *self._history,
                {"role": "user", "content": text},
            ]

        ollama_tools = self.tools.to_ollama_tools()
        use_tools = bool(ollama_tools)
        executed_tools: list[dict[str, Any]] = []
        reply_text = ""

        for _ in range(max(1, config.OLLAMA_MAX_TOOL_ROUNDS)):
            payload: dict[str, Any] = {
                "model": config.OLLAMA_MODEL,
                "messages": working_messages,
                "stream": False,
                "think": config.OLLAMA_THINK,
                "keep_alive": config.OLLAMA_KEEP_ALIVE,
                "options": {
                    "temperature": config.OLLAMA_TEMPERATURE,
                    "num_predict": config.OLLAMA_NUM_PREDICT,
                },
            }
            if use_tools:
                payload["tools"] = ollama_tools

            try:
                data = self._post_ollama_chat(payload)
            except RuntimeError as exc:
                if use_tools and "does not support tools" in str(exc).lower():
                    print(f"[brain] Model '{config.OLLAMA_MODEL}' rejected tools; retrying without tools.")
                    use_tools = False
                    payload.pop("tools", None)
                    data = self._post_ollama_chat(payload)
                else:
                    raise

            msg = data.get("message") or {}
            tool_calls = msg.get("tool_calls") or []
            if not tool_calls:
                reply_text = _clean_reply_text(msg.get("content", ""))
                break

            working_messages.append(msg)
            for tc in tool_calls:
                fn_info = tc.get("function") or {}
                fn_name = fn_info.get("name", "")
                fn_args = _parse_tool_args(fn_info.get("arguments"))
                result = self.tools.execute(fn_name, fn_args)
                executed_tools.append({"name": fn_name, "args": fn_args, "result": result})
                if on_tool_call:
                    on_tool_call(fn_name, fn_args, result)
                working_messages.append(
                    {
                        "role": "tool",
                        "tool_name": fn_name,
                        "content": json.dumps(result, ensure_ascii=False),
                    }
                )

        if reply_text:
            with self._lock:
                self._history.append({"role": "user", "content": text})
                self._history.append({"role": "assistant", "content": reply_text})
                self._trim_history_locked()

        return reply_text, executed_tools

    # -------------------------------------------------------------------------
    # Cloud Text Chat (Deepgram Voice Agent text turn: managed LLM + tools)
    # -------------------------------------------------------------------------
    def reply_cloud_text(
        self,
        user_text: str,
        lang: str = "en",
        on_tool_call: ToolCallback | None = None,
    ) -> tuple[str, list[dict[str, Any]]]:
        """Typed chat path using a short-lived Deepgram Voice Agent session."""
        text = (user_text or "").strip()
        if not text:
            return "", []

        with self._lock:
            context_messages = [
                {
                    "type": "History",
                    "role": "user" if msg.get("role") == "user" else "assistant",
                    "content": str(msg.get("content") or ""),
                }
                for msg in self._history
            ]

        executed_tools: list[dict[str, Any]] = []

        def execute_function(name: str, args: dict[str, Any]) -> dict[str, Any]:
            result = self.tools.execute(name, args)
            executed_tools.append({"name": name, "args": args, "result": result})
            if on_tool_call:
                on_tool_call(name, args, result)
            return result

        reply_text = deepgram_client.run_text_turn(
            user_text=text,
            lang=lang,
            prompt=_system_prompt(lang),
            functions=self.tools.to_deepgram_functions(config.DEEPGRAM_FUNCTIONS_DEFER_UNTIL_EOT),
            execute_function=execute_function,
            context_messages=context_messages,
        )
        reply_text = _clean_reply_text(reply_text)

        with self._lock:
            if reply_text:
                self._history.append({"role": "user", "content": text})
                self._history.append({"role": "assistant", "content": reply_text})
                self._trim_history_locked()

        return reply_text, executed_tools