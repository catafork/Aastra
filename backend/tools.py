from dataclasses import dataclass
from datetime import datetime
import platform
import threading
from typing import Any, Callable


@dataclass
class ToolSpec:
    name: str
    description: str
    parameters: dict[str, Any]
    handler: Callable[..., Any]


class ToolRegistry:
    """Thread-safe registry exporting tool definitions to Deepgram Voice Agent and Ollama."""

    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._tools: dict[str, ToolSpec] = {}

    def register(
        self,
        name: str,
        description: str,
        parameters: dict[str, Any] | None,
        handler: Callable[..., Any],
    ) -> None:
        schema = parameters or {"type": "object", "properties": {}}
        with self._lock:
            self._tools[name] = ToolSpec(
                name=name,
                description=description,
                parameters=schema,
                handler=handler,
            )

    def unregister(self, name: str) -> None:
        with self._lock:
            self._tools.pop(name, None)

    def list_names(self) -> list[str]:
        with self._lock:
            return sorted(self._tools.keys())

    def __bool__(self) -> bool:
        with self._lock:
            return bool(self._tools)

    def execute(self, name: str, args: dict[str, Any] | None = None) -> dict[str, Any]:
        """Run a registered tool safely and always return a JSON-serializable dict."""
        with self._lock:
            spec = self._tools.get(name)
        if spec is None:
            return {"ok": False, "error": f"Unknown tool: {name}"}

        call_args = dict(args or {})
        try:
            result = spec.handler(**call_args)
            if isinstance(result, dict):
                return {"ok": True, **result} if "ok" not in result else result
            return {"ok": True, "result": result}
        except Exception as exc:
            return {"ok": False, "error": f"{type(exc).__name__}: {exc}"}

    def to_deepgram_functions(self, defer_until_eot: bool = True) -> list[dict[str, Any]]:
        """Export tools for the Deepgram Voice Agent think.functions config."""
        with self._lock:
            specs = list(self._tools.values())
        functions: list[dict[str, Any]] = []
        for spec in specs:
            entry: dict[str, Any] = {
                "name": spec.name,
                "description": spec.description,
                "parameters": spec.parameters,
            }
            if defer_until_eot:
                entry["defer_until_eot"] = True
            functions.append(entry)
        return functions

    def to_ollama_tools(self) -> list[dict[str, Any]]:
        """Export tools for Ollama /api/chat."""
        with self._lock:
            specs = list(self._tools.values())
        return [
            {
                "type": "function",
                "function": {
                    "name": spec.name,
                    "description": spec.description,
                    "parameters": spec.parameters,
                },
            }
            for spec in specs
        ]


def _get_current_time() -> dict[str, str]:
    now = datetime.now().astimezone()
    return {
        "local_time": now.strftime("%Y-%m-%d %H:%M:%S"),
        "day_of_week": now.strftime("%A"),
        "timezone": str(now.tzinfo or "local"),
    }


def _get_system_info() -> dict[str, str]:
    return {
        "os": f"{platform.system()} {platform.release()}",
        "python": platform.python_version(),
        "local_time": datetime.now().astimezone().strftime("%Y-%m-%d %H:%M:%S"),
    }


def build_default_registry() -> ToolRegistry:
    """Starter registry with safe read-only tools. Teammates add more via register()."""
    registry = ToolRegistry()
    registry.register(
        name="get_current_time",
        description="Return the user's current local date, time, day of week, and timezone.",
        parameters={"type": "object", "properties": {}},
        handler=_get_current_time,
    )
    registry.register(
        name="get_system_info",
        description="Return basic host OS, Python version, and local clock details.",
        parameters={"type": "object", "properties": {}},
        handler=_get_system_info,
    )
    return registry