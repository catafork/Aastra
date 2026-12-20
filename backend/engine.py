import threading
from typing import Any, Callable

try:
    from . import config
    from .brain import AastraBrain
    from .tools import ToolRegistry, build_default_registry
    from .voice import AastraVoice, LANGUAGE_LABELS, detect_language_switch_command
    from .workspace_tools import register_workspace_tools
except ImportError:
    import config
    from brain import AastraBrain
    from tools import ToolRegistry, build_default_registry
    from voice import AastraVoice, LANGUAGE_LABELS, detect_language_switch_command
    from workspace_tools import register_workspace_tools

EventCallback = Callable[[dict[str, Any]], None]


class AastraEngine:
    """UI-agnostic AASTRA backend controller for voice, text, tools, and fallback."""

    def __init__(
        self,
        mode: str | None = None,
        language: str | None = None,
        on_event: EventCallback | None = None,
        tools: ToolRegistry | None = None,
        require_wake_word: bool | None = None,
    ) -> None:
        self._lifecycle_lock = threading.RLock()
        self._stop_event = threading.Event()
        self._playback_stop_event = threading.Event()
        self._worker: threading.Thread | None = None
        self._on_event = on_event or self._default_event_printer
        self._owner_id: str | None = None

        self.tools: ToolRegistry = tools if tools is not None else build_default_registry()
        register_workspace_tools(self.tools, lambda: self._owner_id)
        self.brain = AastraBrain(tools=self.tools)
        self.voice = AastraVoice(
            mode=mode,
            language=language,
            require_wake_word=require_wake_word,
        )

    def _default_event_printer(self, event: dict[str, Any]) -> None:
        etype = event.get("type")
        if etype == "status":
            print(f"  [{event['value']}]", flush=True)
        elif etype == "turn":
            role = "You   " if event["role"] == "user" else "AASTRA"
            extra = (
                f" (ttfa {event['ttfa_sec']:.2f}s)"
                if event["role"] == "assistant" and event.get("ttfa_sec") is not None
                else ""
            )
            print(f"{role}[{event['lang']}]{extra}: {event['text']}", flush=True)
        elif etype == "tool_call":
            print(f"  [tool] {event['name']}({event['args']}) -> {event['result']}", flush=True)
        elif etype == "error":
            print(f"  [error] {event['message']}", flush=True)

    def _emit(self, payload: dict[str, Any]) -> None:
        try:
            self._on_event(payload)
        except Exception as exc:
            print(f"[engine] on_event handler error: {exc}")

    def _on_status(self, value: str) -> None:
        self._emit(
            {
                "type": "status",
                "value": value,
                "mode": self.voice.mode,
                "language": self.voice.language,
                "awake": self.voice.is_awake,
                "require_wake_word": self.voice.require_wake_word,
            }
        )

    def _on_turn(self, lang: str, heard: str, replied: str, ttfa_sec: float) -> None:
        eng = (
            f"cloud/{config.CLOUD_LIVE_LABEL}"
            if self.voice.mode == "cloud"
            else f"local/{config.OLLAMA_MODEL}"
        )
        if heard:
            self._emit(
                {
                    "type": "turn",
                    "role": "user",
                    "text": heard,
                    "lang": lang,
                    "engine": eng,
                    "ttfa_sec": None,
                }
            )
        if replied:
            self._emit(
                {
                    "type": "turn",
                    "role": "assistant",
                    "text": replied,
                    "lang": lang,
                    "engine": eng,
                    "ttfa_sec": ttfa_sec,
                }
            )

    def _on_tool_call(self, name: str, args: dict[str, Any], result: dict[str, Any]) -> None:
        self._emit({"type": "tool_call", "name": name, "args": args, "result": result})

    # -------------------------------------------------------------------------
    # Lifecycle
    # -------------------------------------------------------------------------
    @property
    def is_running(self) -> bool:
        return self._worker is not None and self._worker.is_alive()

    def _run_loop(self, run_stop: threading.Event) -> None:
        def on_status_guarded(value: str) -> None:
            if run_stop.is_set():
                return
            self._on_status(value)

        def on_turn_guarded(lang: str, heard: str, replied: str, ttfa_sec: float) -> None:
            if run_stop.is_set():
                return
            self._on_turn(lang, heard, replied, ttfa_sec)

        def on_tool_guarded(name: str, args: dict[str, Any], result: dict[str, Any]) -> None:
            if run_stop.is_set():
                return
            self._on_tool_call(name, args, result)

        def on_language_guarded(lang: str) -> None:
            if run_stop.is_set():
                return
            self._emit({"type": "language_changed", "language": lang})

        try:
            if self.voice.mode == "cloud":
                ok = self.voice.run_live(
                    on_status=on_status_guarded,
                    on_turn=on_turn_guarded,
                    on_tool_call=on_tool_guarded,
                    on_language_change=on_language_guarded,
                    tools=self.tools,
                    stop_event=run_stop,
                )
                if not ok and not run_stop.is_set() and config.AUTO_FALLBACK_TO_LOCAL:
                    self._emit(
                        {
                            "type": "error",
                            "message": "Cloud Live unavailable — switching to Local Backup Mode.",
                        }
                    )
                    self.voice.set_mode("local")
                    self._emit({"type": "mode_changed", "mode": "local"})
                    self.voice.run_local_loop(
                        brain=self.brain,
                        on_status=on_status_guarded,
                        on_turn=on_turn_guarded,
                        on_tool_call=on_tool_guarded,
                        on_language_change=on_language_guarded,
                        stop_event=run_stop,
                    )
            else:
                self.voice.run_local_loop(
                    brain=self.brain,
                    on_status=on_status_guarded,
                    on_turn=on_turn_guarded,
                    on_tool_call=on_tool_guarded,
                    on_language_change=on_language_guarded,
                    stop_event=run_stop,
                )
        except Exception as exc:
            if not run_stop.is_set():
                self._emit({"type": "error", "message": f"Backend loop crashed: {exc}"})
        finally:
            if self._stop_event is run_stop or not self.is_running:
                self._on_status("Stopped")

    def start(self, require_wake_word: bool | None = None) -> None:
        with self._lifecycle_lock:
            if require_wake_word is not None:
                self.voice.set_require_wake_word(require_wake_word)
            if self.is_running:
                if require_wake_word is False:
                    self.voice.wake()
                self._on_status(
                    "Listening..." if self.voice.is_awake else "Waiting for 'Hey Astra'..."
                )
                return
            if self.voice.language is None:
                self.voice.set_language("en")
            run_stop = threading.Event()
            self._stop_event = run_stop
            self._playback_stop_event = threading.Event()
            self._worker = threading.Thread(
                target=self._run_loop,
                args=(run_stop,),
                name="aastra-voice",
                daemon=True,
            )
            self._worker.start()

    def stop(self, timeout: float = 4.0) -> None:
        with self._lifecycle_lock:
            self._stop_event.set()
            self._playback_stop_event.set()
            self.voice.interrupt_playback()
            worker = self._worker
            if worker is None:
                return
        worker.join(timeout=timeout)
        with self._lifecycle_lock:
            if self._worker is worker and not worker.is_alive():
                self._worker = None

    def wake(self) -> None:
        self.voice.wake()
        self._on_status("Listening...")

    def activate_from_wake_word(self, command: str = "") -> None:
        """Turn voice mode on hands-free after 'Hey Astra' (English or Nepali)."""
        with self._lifecycle_lock:
            self.voice.set_require_wake_word(True)
            self.voice.set_pending_wake_text(command)
            self.voice.wake()
            self.start()
            self._on_status("Wake word detected — Listening...")

    def sleep(self) -> None:
        self.voice.sleep()
        self._on_status("Waiting for 'Hey Astra'..." if self.is_running else "Stopped")

    # -------------------------------------------------------------------------
    # Runtime Controls (called by frontend/ui_bridge.py or teammate modules)
    # -------------------------------------------------------------------------
    def set_mode(self, mode: str) -> None:
        target = mode.strip().lower()
        if target not in ("cloud", "local"):
            raise ValueError("Mode must be 'cloud' or 'local'")
        was_running = self.is_running
        if was_running:
            self.stop()
        self.voice.set_mode(target)
        self._emit({"type": "mode_changed", "mode": target})
        if was_running:
            self.start()

    def set_language(self, lang: str) -> None:
        target = lang.strip().lower()
        self.voice.set_language(target)
        self._emit({"type": "language_changed", "language": target})

    def register_tool(
        self,
        name: str,
        description: str,
        parameters: dict[str, Any] | None,
        handler: Callable[..., Any],
    ) -> None:
        self.tools.register(name=name, description=description, parameters=parameters, handler=handler)
        self.voice.sync_live_tools()

    def clear_history(self) -> None:
        self.brain.clear_history()

    def set_owner_id(self, owner_id: str | None) -> None:
        cleaned = (owner_id or "").strip() or None
        if cleaned != self._owner_id:
            self._owner_id = cleaned
            self.brain.clear_history()

    def send_text(self, text: str, speak_reply: bool = False) -> str:
        """Typed-message entry point for frontends (works even when voice loop is stopped)."""
        clean = (text or "").strip()
        if not clean:
            return ""
        lang = self.voice.language or "en"
        switch_target = detect_language_switch_command(clean)
        if switch_target and switch_target != lang:
            self.set_language(switch_target)
            lang = switch_target
        self._emit(
            {
                "type": "turn",
                "role": "user",
                "text": clean,
                "lang": lang,
                "engine": self.voice.mode,
                "ttfa_sec": None,
            }
        )

        reply_text = ""
        used_engine = ""
        if self.voice.mode == "cloud":
            try:
                reply_text, _ = self.brain.reply_cloud_text(
                    clean,
                    lang=lang,
                    on_tool_call=self._on_tool_call,
                )
                used_engine = f"cloud/{config.DEEPGRAM_LLM_MODEL}"
            except Exception as exc:
                if not config.AUTO_FALLBACK_TO_LOCAL:
                    raise
                self._emit({"type": "error", "message": f"Cloud text failed ({exc}); using Ollama."})
                reply_text, _ = self.brain.reply_local(
                    clean,
                    lang=lang,
                    on_tool_call=self._on_tool_call,
                )
                used_engine = f"local/{config.OLLAMA_MODEL}"
        else:
            reply_text, _ = self.brain.reply_local(
                clean,
                lang=lang,
                on_tool_call=self._on_tool_call,
            )
            used_engine = f"local/{config.OLLAMA_MODEL}"

        if reply_text:
            self._emit(
                {
                    "type": "turn",
                    "role": "assistant",
                    "text": reply_text,
                    "lang": lang,
                    "engine": used_engine,
                    "ttfa_sec": None,
                }
            )
            if speak_reply and not self._playback_stop_event.is_set():
                self.voice.speak(
                    reply_text,
                    lang=lang,
                    on_status=self._on_status,
                    stop_event=self._playback_stop_event,
                )

        return reply_text

    def get_state(self) -> dict[str, Any]:
        ollama_ok, ollama_detail = self.brain.check_ollama_health()
        env_file = getattr(config, "ACTIVE_ENV_FILE", getattr(config, "ENV_FILE", config.BASE_DIR / ".env"))
        return {
            "running": self.is_running,
            "awake": self.voice.is_awake,
            "require_wake_word": self.voice.require_wake_word,
            "mode": self.voice.mode,
            "language": self.voice.language,
            "mic_name": self.voice.mic_name,
            "nvidia_broadcast": self.voice.using_nvidia_broadcast,
            "cloud_key_set": bool(config.DEEPGRAM_API_KEY),
            "env_file": str(env_file),
            "piper_en_ok": config.PIPER_EN_MODEL.exists(),
            "piper_ne_ok": config.PIPER_NE_MODEL.exists(),
            "ollama_ok": ollama_ok,
            "ollama_detail": ollama_detail,
            "registered_tools": self.tools.list_names(),
            "history_len": self.brain.history_len,
        }


if __name__ == "__main__":
    engine = AastraEngine()
    state = engine.get_state()
    print("\n=== AASTRA Backend Health ===")
    print(f"  Env file      : {state['env_file']} (key set: {state['cloud_key_set']})")
    print(f"  Piper voices  : EN={state['piper_en_ok']} | NE={state['piper_ne_ok']}")
    print(f"  Local Ollama  : {state['ollama_ok']} ({state['ollama_detail']})")
    print(f"  Tools loaded  : {state['registered_tools']}")

    if engine.voice.language is None:
        engine.voice.select_language_interactive(on_status=engine._on_status)

    engine.start()
    print(
        f"\nBackend running ({engine.voice.mode.upper()} / {LANGUAGE_LABELS[engine.voice.language]})."
    )
    print("Commands: /mode cloud | /mode local | /lang en | /lang ne | /text <msg> | /state | /clear | /quit\n")

    try:
        while True:
            raw = input().strip()
            if not raw:
                continue
            if raw == "/quit":
                break
            elif raw == "/mode cloud":
                engine.set_mode("cloud")
            elif raw == "/mode local":
                engine.set_mode("local")
            elif raw == "/lang en":
                engine.set_language("en")
            elif raw == "/lang ne":
                engine.set_language("ne")
            elif raw == "/state":
                print(engine.get_state())
            elif raw == "/clear":
                engine.clear_history()
                print("[engine] History cleared.")
            elif raw.startswith("/text "):
                engine.send_text(raw[6:])
            else:
                engine.send_text(raw)
    except (KeyboardInterrupt, EOFError):
        pass
    finally:
        engine.stop()
        print("Backend stopped.")