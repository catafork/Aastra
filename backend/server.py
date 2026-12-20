"""HTTP + SSE bridge server exposing AastraEngine to the Node/React frontend.

Uses Python's standard library (ThreadingHTTPServer) so no extra packages
beyond Aastra/requirements.txt are needed.
"""

from __future__ import annotations

from collections import deque
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import queue
import sys
import threading
import time
from typing import TYPE_CHECKING, Any
from urllib.parse import urlparse

try:
    from . import config
except ImportError:
    import config

if TYPE_CHECKING:
    from .engine import AastraEngine


def _load_voice_engine_cls():
    try:
        from .engine import AastraEngine
    except ImportError:
        from engine import AastraEngine
    return AastraEngine


def _is_sleep_command(text: str) -> bool:
    try:
        from .voice import is_sleep_command
    except ImportError:
        from voice import is_sleep_command
    return is_sleep_command(text)


class _CombinedStopEvent:
    """Duck-typed stop_event that trips when any guarded event is set."""

    def __init__(self, *events: threading.Event) -> None:
        self._events = events

    def is_set(self) -> bool:
        return any(event.is_set() for event in self._events)


class _BridgeHTTPServer(ThreadingHTTPServer):
    daemon_threads = True

    def handle_error(self, request: Any, client_address: Any) -> None:
        exc = sys.exc_info()[1]
        if isinstance(exc, (ConnectionAbortedError, ConnectionResetError, BrokenPipeError)):
            return
        super().handle_error(request, client_address)


class EventHub:
    """Thread-safe pub/sub fanout for Server-Sent Events (SSE)."""

    def __init__(self, maxlen: int = 50) -> None:
        self._lock = threading.Lock()
        self._clients: list[queue.Queue[dict[str, Any]]] = []
        self._recent: deque[dict[str, Any]] = deque(maxlen=maxlen)

    def publish(self, event: dict[str, Any]) -> None:
        enriched = {"ts": time.time(), **event}
        with self._lock:
            self._recent.append(enriched)
            dead: list[queue.Queue[dict[str, Any]]] = []
            for q in self._clients:
                try:
                    q.put_nowait(enriched)
                except queue.Full:
                    dead.append(q)
            for q in dead:
                if q in self._clients:
                    self._clients.remove(q)

    def subscribe(self) -> queue.Queue[dict[str, Any]]:
        q: queue.Queue[dict[str, Any]] = queue.Queue(maxsize=200)
        with self._lock:
            self._clients.append(q)
        return q

    def unsubscribe(self, q: queue.Queue[dict[str, Any]]) -> None:
        with self._lock:
            if q in self._clients:
                self._clients.remove(q)

    def recent(self) -> list[dict[str, Any]]:
        with self._lock:
            return list(self._recent)


class AastraBridgeServer:
    """Manages a single AastraEngine instance behind a local HTTP/SSE API."""

    def __init__(
        self,
        host: str | None = None,
        port: int | None = None,
        mode: str | None = None,
        language: str | None = None,
        lazy_engine: bool = True,
    ) -> None:
        self.host = host or config.BACKEND_HOST
        self.port = int(port if port is not None else config.BACKEND_PORT)
        self._default_mode = mode
        self._default_language = language or "en"
        self._owner_id: str | None = None
        self.events = EventHub()
        self._engine_lock = threading.RLock()
        self._engine: AastraEngine | None = None
        self._engine_error: str | None = None
        self._httpd: ThreadingHTTPServer | None = None
        self._shutdown_event = threading.Event()
        self._wake_monitor_thread: threading.Thread | None = None
        self._wake_gate = threading.Lock()
        self._wake_listen_abort = threading.Event()
        self._wake_pause = threading.Event()

        if not lazy_engine:
            self.get_engine()

    def _on_event(self, event: dict[str, Any]) -> None:
        self.events.publish(event)
        etype = event.get("type")
        if etype == "status":
            print(f"[backend] {event.get('value')}", flush=True)
        elif etype == "turn":
            role = "You" if event.get("role") == "user" else "AASTRA"
            print(f"[backend] {role}[{event.get('lang')}]: {event.get('text')}", flush=True)
        elif etype == "tool_call":
            print(f"[backend] tool {event.get('name')} -> {event.get('result')}", flush=True)
        elif etype == "error":
            print(f"[backend] error: {event.get('message')}", flush=True)

    def get_engine(self) -> AastraEngine:
        with self._engine_lock:
            if self._engine is None:
                try:
                    engine_cls = _load_voice_engine_cls()
                    self._engine = engine_cls(
                        mode=self._default_mode,
                        language=self._default_language,
                        on_event=self._on_event,
                    )
                    if self._owner_id:
                        self._engine.set_owner_id(self._owner_id)
                    self._engine_error = None
                except Exception as exc:
                    self._engine_error = str(exc)
                    raise
            elif self._owner_id:
                self._engine.set_owner_id(self._owner_id)
            return self._engine

    def safe_state(self) -> dict[str, Any]:
        with self._engine_lock:
            engine = self._engine
            err = self._engine_error
        if engine is None:
            return {
                "ok": True,
                "backend_ready": True,
                "engine_initialized": False,
                "running": False,
                "mode": self._default_mode or config.AASTRA_MODE,
                "language": self._default_language,
                "cloud_key_set": bool(config.DEEPGRAM_API_KEY),
                "piper_en_ok": config.PIPER_EN_MODEL.exists(),
                "piper_ne_ok": config.PIPER_NE_MODEL.exists(),
                "env_file": str(config.ACTIVE_ENV_FILE),
                "error": err,
            }
        state = engine.get_state()
        return {
            "ok": True,
            "backend_ready": True,
            "engine_initialized": True,
            **state,
        }

    # -------------------------------------------------------------------------
    # Always-on wake-word standby (activates voice mode without any button press)
    # -------------------------------------------------------------------------
    def _start_wake_monitor(self) -> None:
        if not config.WAKE_WORD_AUTO_ACTIVATE:
            print(
                "[backend] Wake-word auto-activation disabled (AASTRA_WAKE_AUTO_ACTIVATE=false).",
                flush=True,
            )
            return
        if self._wake_monitor_thread is not None and self._wake_monitor_thread.is_alive():
            return
        self._wake_listen_abort.clear()
        self._wake_pause.clear()
        self._wake_monitor_thread = threading.Thread(
            target=self._wake_monitor_loop,
            name="aastra-wake-monitor",
            daemon=True,
        )
        self._wake_monitor_thread.start()

    def _wake_monitor_loop(self) -> None:
        print(
            "[backend] Wake-word standby active — say 'Hey Astra' / 'हे आस्त्रा' to turn on voice mode.",
            flush=True,
        )
        preload_started = False
        pause_since = 0.0
        last_mic_error = ""
        last_engine_error = ""

        while not self._shutdown_event.is_set():
            try:
                engine = self.get_engine()
                last_engine_error = ""
            except Exception as exc:
                err_text = str(exc)
                if err_text != last_engine_error:
                    print(f"[backend] Wake listener waiting for voice engine ({exc}).", flush=True)
                    last_engine_error = err_text
                self._shutdown_event.wait(5.0)
                continue

            if not preload_started and engine.voice.mode == "cloud":
                preload_started = True
                threading.Thread(
                    target=engine.voice.preload_wake_stt,
                    name="aastra-wake-stt-preload",
                    daemon=True,
                ).start()

            if self._wake_pause.is_set():
                if not engine.is_running:
                    if pause_since == 0.0:
                        pause_since = time.monotonic()
                    elif time.monotonic() - pause_since > 1.5:
                        # Voice worker exited on its own (e.g. fatal cloud error).
                        self._wake_pause.clear()
                        pause_since = 0.0
                else:
                    pause_since = 0.0
                self._shutdown_event.wait(0.25)
                continue
            pause_since = 0.0

            if engine.is_running:
                self._shutdown_event.wait(0.25)
                continue

            audio = None
            with self._wake_gate:
                if self._shutdown_event.is_set() or self._wake_pause.is_set() or engine.is_running:
                    continue
                self._wake_listen_abort.clear()
                try:
                    audio = engine.voice.record_until_silence(
                        max_speech_seconds=config.WAKE_AUTO_MAX_SPEECH_SEC,
                        start_timeout_seconds=config.WAKE_AUTO_LISTEN_TIMEOUT_SEC,
                        silence_seconds=config.WAKE_AUTO_SILENCE_SEC,
                        stop_event=_CombinedStopEvent(
                            self._shutdown_event,
                            self._wake_listen_abort,
                        ),
                    )
                    last_mic_error = ""
                except Exception as exc:
                    error_text = str(exc)
                    if error_text != last_mic_error:
                        print(f"[backend] Wake listener mic error: {exc}", flush=True)
                        last_mic_error = error_text
                    self._shutdown_event.wait(2.0)
                    continue

            if self._shutdown_event.is_set() or self._wake_pause.is_set() or engine.is_running:
                continue
            if audio is None or audio.size == 0:
                continue

            try:
                detected, command, heard = engine.voice.detect_wake_from_audio(audio)
            except Exception as exc:
                print(f"[backend] Wake listener STT error: {exc}", flush=True)
                continue

            if self._shutdown_event.is_set() or self._wake_pause.is_set() or engine.is_running:
                continue
            if not detected:
                continue
            if command and _is_sleep_command(command):
                continue
            self._activate_from_wake(engine, heard, command)

    def _activate_from_wake(self, engine: AastraEngine, heard: str, command: str) -> None:
        self._wake_pause.set()
        self._wake_listen_abort.set()
        activated = False
        with self._wake_gate:
            if self._shutdown_event.is_set() or engine.is_running:
                return
            if self._owner_id:
                engine.set_owner_id(self._owner_id)
            try:
                engine.activate_from_wake_word(command)
                activated = True
            except Exception as exc:
                print(f"[backend] Wake word activation failed: {exc}", flush=True)
                self._wake_pause.clear()
                return

        if not activated:
            return
        print(
            f"[backend] Wake word detected ({heard!r}) — voice mode activated automatically.",
            flush=True,
        )
        self.events.publish(
            {
                "type": "wake_word",
                "detected": True,
                "text": heard,
                "command": command,
                "awake": True,
            }
        )
        self.events.publish({"type": "state", "state": self.safe_state()})

    def _make_handler(self):
        bridge = self

        class Handler(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def log_message(self, format: str, *args: Any) -> None:
                # Keep console output crisp (skip health-poll spam)
                if args and "/health" in str(args[0]):
                    return
                super().log_message(format, *args)

            def _send_cors_headers(self) -> None:
                origin = self.headers.get("Origin", "")
                if origin.startswith("http://localhost:") or origin.startswith("http://127.0.0.1:"):
                    self.send_header("Access-Control-Allow-Origin", origin)
                    self.send_header("Vary", "Origin")
                self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
                self.send_header("Access-Control-Allow-Headers", "Content-Type, Authorization")

            def _send_json(self, payload: dict[str, Any], status: int = HTTPStatus.OK) -> None:
                body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
                self.send_response(status)
                self.send_header("Content-Type", "application/json; charset=utf-8")
                self.send_header("Content-Length", str(len(body)))
                self._send_cors_headers()
                self.end_headers()
                self.wfile.write(body)

            def _read_json(self) -> dict[str, Any]:
                length_raw = self.headers.get("Content-Length", "0").strip()
                try:
                    length = int(length_raw)
                except ValueError:
                    return {}
                if length <= 0 or length > 1_048_576:
                    return {}
                raw = self.rfile.read(length)
                if not raw:
                    return {}
                try:
                    parsed = json.loads(raw.decode("utf-8"))
                    return parsed if isinstance(parsed, dict) else {}
                except json.JSONDecodeError:
                    return {}

            def do_OPTIONS(self) -> None:  # noqa: N802
                self.send_response(HTTPStatus.NO_CONTENT)
                self._send_cors_headers()
                self.send_header("Content-Length", "0")
                self.end_headers()

            def do_GET(self) -> None:  # noqa: N802
                path = urlparse(self.path).path.rstrip("/") or "/"
                if path in ("/", "/health", "/api/aastra/health"):
                    self._send_json(
                        {
                            "ok": True,
                            "service": "aastra-backend",
                            "running": bridge._engine.is_running if bridge._engine else False,
                        }
                    )
                    return

                if path == "/api/aastra/state":
                    self._send_json(bridge.safe_state())
                    return

                if path == "/api/aastra/events":
                    self._handle_sse()
                    return

                self._send_json({"ok": False, "error": f"Not found: {path}"}, HTTPStatus.NOT_FOUND)

            def _handle_sse(self) -> None:
                self.send_response(HTTPStatus.OK)
                self.send_header("Content-Type", "text/event-stream; charset=utf-8")
                self.send_header("Cache-Control", "no-cache")
                self.send_header("Connection", "keep-alive")
                self.send_header("X-Accel-Buffering", "no")
                self._send_cors_headers()
                self.end_headers()

                sub = bridge.events.subscribe()
                try:
                    # Send initial snapshot so clients sync immediately
                    hello = json.dumps(
                        {"type": "state", "state": bridge.safe_state()},
                        ensure_ascii=False,
                    )
                    self.wfile.write(f"data: {hello}\n\n".encode("utf-8"))
                    self.wfile.flush()

                    while not bridge._shutdown_event.is_set():
                        try:
                            event = sub.get(timeout=15.0)
                            payload = json.dumps(event, ensure_ascii=False)
                            self.wfile.write(f"data: {payload}\n\n".encode("utf-8"))
                            self.wfile.flush()
                        except queue.Empty:
                            self.wfile.write(b": keepalive\n\n")
                            self.wfile.flush()
                except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError, OSError):
                    return
                finally:
                    bridge.events.unsubscribe(sub)

            def do_POST(self) -> None:  # noqa: N802
                path = urlparse(self.path).path.rstrip("/") or "/"
                body = self._read_json()
                try:
                    if path == "/api/aastra/owner":
                        owner_id = str(body.get("owner_id") or "").strip()
                        if owner_id:
                            bridge._owner_id = owner_id
                            if bridge._engine is not None:
                                bridge._engine.set_owner_id(owner_id)
                        self._send_json({"ok": True, "state": bridge.safe_state()})
                        return

                    if path == "/api/aastra/start":
                        owner_id = str(body.get("owner_id") or "").strip()
                        if owner_id:
                            bridge._owner_id = owner_id
                        bridge._wake_pause.set()
                        bridge._wake_listen_abort.set()
                        with bridge._wake_gate:
                            engine = bridge.get_engine()
                            wake_req = body.get("require_wake_word")
                            require_wake = (
                                config.WAKE_WORD_ENABLED
                                if wake_req is None
                                else bool(wake_req)
                            )
                            engine.start(require_wake_word=require_wake)
                        self._send_json({"ok": True, "state": bridge.safe_state()})
                        return

                    if path == "/api/aastra/stop":
                        if bridge._engine is not None:
                            bridge._engine.stop()
                        bridge._wake_pause.clear()
                        self._send_json({"ok": True, "state": bridge.safe_state()})
                        return

                    if path == "/api/aastra/mode":
                        mode = str(body.get("mode", "")).strip().lower()
                        if mode not in ("cloud", "local"):
                            self._send_json(
                                {"ok": False, "error": "Mode must be 'cloud' or 'local'."},
                                HTTPStatus.BAD_REQUEST,
                            )
                            return
                        bridge._default_mode = mode
                        if bridge._engine is not None:
                            bridge._engine.set_mode(mode)
                        else:
                            bridge.events.publish({"type": "mode_changed", "mode": mode})
                        self._send_json({"ok": True, "state": bridge.safe_state()})
                        return

                    if path == "/api/aastra/language":
                        lang = str(body.get("language", "")).strip().lower()
                        if lang not in ("en", "ne"):
                            self._send_json(
                                {"ok": False, "error": "Language must be 'en' or 'ne'."},
                                HTTPStatus.BAD_REQUEST,
                            )
                            return
                        bridge._default_language = lang
                        if bridge._engine is not None:
                            bridge._engine.set_language(lang)
                        else:
                            bridge.events.publish({"type": "language_changed", "language": lang})
                        self._send_json({"ok": True, "state": bridge.safe_state()})
                        return

                    if path == "/api/aastra/clear":
                        if bridge._engine is not None:
                            bridge._engine.clear_history()
                        self._send_json({"ok": True})
                        return

                    if path == "/api/aastra/text":
                        text = str(body.get("text", "")).strip()
                        if not text:
                            self._send_json(
                                {"ok": False, "error": "Text message cannot be empty."},
                                HTTPStatus.BAD_REQUEST,
                            )
                            return
                        speak_reply = bool(body.get("speak_reply", False))
                        owner_id = str(body.get("owner_id") or "").strip()
                        if owner_id:
                            bridge._owner_id = owner_id
                        engine = bridge.get_engine()
                        reply = engine.send_text(text, speak_reply=speak_reply)
                        self._send_json(
                            {
                                "ok": True,
                                "reply": reply,
                                "mode": engine.voice.mode,
                                "language": engine.voice.language,
                            }
                        )
                        return

                    self._send_json(
                        {"ok": False, "error": f"Not found: {path}"},
                        HTTPStatus.NOT_FOUND,
                    )
                except Exception as exc:
                    self._send_json(
                        {"ok": False, "error": f"{type(exc).__name__}: {exc}"},
                        HTTPStatus.INTERNAL_SERVER_ERROR,
                    )

        return Handler

    def serve_forever(self) -> None:
        self._shutdown_event.clear()
        self._httpd = _BridgeHTTPServer((self.host, self.port), self._make_handler())
        print(f"[backend] AASTRA HTTP/SSE bridge listening on http://{self.host}:{self.port}", flush=True)
        self._start_wake_monitor()
        try:
            self._httpd.serve_forever()
        finally:
            self.shutdown()

    def shutdown(self) -> None:
        self._shutdown_event.set()
        self._wake_listen_abort.set()
        if self._engine is not None:
            try:
                self._engine.stop()
            except Exception:
                pass
        monitor = self._wake_monitor_thread
        if monitor is not None and monitor is not threading.current_thread() and monitor.is_alive():
            monitor.join(timeout=1.5)
        self._wake_monitor_thread = None
        if self._httpd is not None:
            try:
                self._httpd.server_close()
            except Exception:
                pass
            self._httpd = None


def run_bridge_server(
    host: str | None = None,
    port: int | None = None,
    mode: str | None = None,
    language: str | None = None,
    eager: bool = False,
) -> None:
    server = AastraBridgeServer(
        host=host,
        port=port,
        mode=mode,
        language=language,
        lazy_engine=not eager,
    )
    server.serve_forever()


if __name__ == "__main__":
    run_bridge_server()
