from __future__ import annotations

import inspect
import os
import sys
import time
from collections import deque
from typing import Callable

from PySide6.QtCore import QObject, QThread, QTimer, Signal
from PySide6.QtWidgets import QApplication

import brain
import config
import tools
import voice
from ui import AastraHUD

_VALID_ENGINES = ("LOCAL", "CLOUD")
_EXPECTED_LOG_SIGNATURE = "append_log(message: str, level: str = 'INFO')"
_MESSAGE_LOG_PARAMS = {"message", "text", "msg", "line", "entry", "log"}
_LEVEL_LOG_PARAMS = {"level", "severity", "kind", "category", "type"}
_SPEAKER_FIRST_PARAMS = {"speaker", "sender", "role", "source", "author"}
_REQUIRED_HUD_METHODS = (
    "set_state",
    "set_ai_mode",
    "update_telemetry",
    "append_log",
    "show_low_stock_alerts",
)
_REQUIRED_HUD_SIGNALS = ("text_submitted", "voice_triggered", "mode_changed")
_EMITTED_CONTRACT_WARNINGS: set[str] = set()
_UNFINISHED_THREADS: set[QThread] = set()


def _error_text(exc: Exception) -> str:
    return str(exc).strip() or exc.__class__.__name__


def _warn_contract_once(key: str, message: str) -> None:
    if key in _EMITTED_CONTRACT_WARNINGS:
        return
    _EMITTED_CONTRACT_WARNINGS.add(key)
    print(f"[{config.APP_NAME}] CONTRACT WARNING: {message}", file=sys.stderr)


def _build_log_adapter(hud: AastraHUD) -> Callable[[str, str], None]:
    """Adapt AastraHUD.append_log to the controller's (message, level) calls.

    Agreed contract: append_log(message: str, level: str = "INFO").
    Speaker-first implementations get a compatibility adapter and one visible
    warning. Unrecognized signatures are called as (message, level) and warned
    about once per process so contract drift is caught before the demo.
    """
    method = getattr(hud, "append_log", None)
    if not callable(method):
        raise TypeError("AastraHUD.append_log(message, level) is required")

    try:
        params = list(inspect.signature(method).parameters.values())
    except (TypeError, ValueError):
        params = []

    positional = [
        param.name.lower()
        for param in params
        if param.kind in (inspect.Parameter.POSITIONAL_ONLY, inspect.Parameter.POSITIONAL_OR_KEYWORD)
    ]
    has_varargs = any(param.kind is inspect.Parameter.VAR_POSITIONAL for param in params)
    first = positional[0] if positional else ""
    second = positional[1] if len(positional) > 1 else ""

    if first in _SPEAKER_FIRST_PARAMS:
        _warn_contract_once(
            "append_log_speaker_first",
            f"AastraHUD.append_log{tuple(positional)} differs from {_EXPECTED_LOG_SIGNATURE}; "
            "using speaker-first compatibility adapter.",
        )

        def speaker_first_adapter(message: str, level: str) -> None:
            method(level, message)

        return speaker_first_adapter

    if first in _MESSAGE_LOG_PARAMS and (
        second in _LEVEL_LOG_PARAMS or (not second and has_varargs)
    ):
        def message_first_adapter(message: str, level: str) -> None:
            method(message, level)

        return message_first_adapter

    if not positional:
        def varargs_adapter(message: str, level: str) -> None:
            method(message, level)

        return varargs_adapter

    _warn_contract_once(
        "append_log_unknown_signature",
        f"AastraHUD.append_log{tuple(positional)} differs from {_EXPECTED_LOG_SIGNATURE}; "
        "calling it as (message, level).",
    )

    def fallback_adapter(message: str, level: str) -> None:
        method(message, level)

    return fallback_adapter


class CommandThread(QThread):
    result_ready = Signal(dict)
    failed = Signal(str)

    def __init__(self, text: str, mode: str, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._text = text
        self._mode = mode

    def run(self) -> None:
        if self.isInterruptionRequested():
            return
        try:
            result = brain.process_command(self._text, mode=self._mode)
        except Exception as exc:
            if not self.isInterruptionRequested():
                self.failed.emit(_error_text(exc))
            return
        if self.isInterruptionRequested():
            return
        if not isinstance(result, dict):
            self.failed.emit("process_command() must return a dict")
            return
        self.result_ready.emit(result)


class VoiceThread(QThread):
    transcribed = Signal(str)
    failed = Signal(str)

    def run(self) -> None:
        if self.isInterruptionRequested():
            return
        try:
            text = voice.record_and_transcribe()
        except Exception as exc:
            if not self.isInterruptionRequested():
                self.failed.emit(_error_text(exc))
            return
        if self.isInterruptionRequested():
            return
        self.transcribed.emit(str(text or "").strip())


class SpeechThread(QThread):
    failed = Signal(str)

    def __init__(self, text: str, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._text = text

    def run(self) -> None:
        if self.isInterruptionRequested():
            return
        try:
            voice.speak(self._text)
        except Exception as exc:
            if not self.isInterruptionRequested():
                self.failed.emit(_error_text(exc))


class TelemetryThread(QThread):
    telemetry_ready = Signal(dict)
    alerts_ready = Signal(list)
    cycle_finished = Signal(bool)
    failed = Signal(str)

    def run(self) -> None:
        if self.isInterruptionRequested():
            return

        ok = True
        try:
            telemetry = tools.get_system_telemetry()
            if isinstance(telemetry, dict):
                self.telemetry_ready.emit(telemetry)
            else:
                ok = False
                self.failed.emit("Telemetry unavailable: get_system_telemetry() did not return a dict")
        except Exception as exc:
            ok = False
            self.failed.emit(f"Telemetry unavailable: {_error_text(exc)}")

        if self.isInterruptionRequested():
            return

        try:
            alerts = tools.get_low_stock_items()
            self.alerts_ready.emit(list(alerts) if alerts else [])
        except Exception as exc:
            ok = False
            self.failed.emit(f"Low-stock check failed: {_error_text(exc)}")

        if not self.isInterruptionRequested():
            self.cycle_finished.emit(ok)


def _retain_unfinished_thread(thread: QThread) -> None:
    print(
        f"[{config.APP_NAME}] Shutdown grace period elapsed; "
        f"{type(thread).__name__} is still finishing in the background.",
        file=sys.stderr,
    )
    thread.setParent(None)
    _UNFINISHED_THREADS.add(thread)
    thread.finished.connect(thread.deleteLater)


class AastraController(QObject):
    """Connects the HUD to brain, voice, and tools without blocking the UI."""

    def __init__(self, hud: AastraHUD, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self.hud = hud
        self.mode = config.AI_MODE
        self._shutting_down = False
        self._log_adapter = _build_log_adapter(hud)

        self._pending_commands: deque[tuple[str, str]] = deque()
        self._pending_speech: deque[str] = deque()
        self._command_thread: CommandThread | None = None
        self._voice_thread: VoiceThread | None = None
        self._speech_thread: SpeechThread | None = None
        self._telemetry_thread: TelemetryThread | None = None
        self._last_telemetry_error: str | None = None
        self._telemetry_success_streak = 0

        self.hud.text_submitted.connect(self._on_text_submitted)
        self.hud.voice_triggered.connect(self._on_voice_triggered)
        self.hud.mode_changed.connect(self._on_mode_changed)
        self.hud.set_ai_mode(self.mode)
        self.hud.set_state("IDLE")

        self._telemetry_timer = QTimer(self)
        self._telemetry_timer.setInterval(config.TELEMETRY_INTERVAL_MS)
        self._telemetry_timer.timeout.connect(self._poll_telemetry)

    def start(self) -> None:
        if self._shutting_down:
            return
        self._telemetry_timer.start()
        QTimer.singleShot(0, self._poll_telemetry)

    def shutdown(self) -> None:
        """Stop the HUD timer and cooperatively drain workers without force-killing them."""
        if self._shutting_down:
            return
        self._shutting_down = True
        self._telemetry_timer.stop()
        self._pending_commands.clear()
        self.interrupt_speech(clear_queue=True)

        threads = (
            self._command_thread,
            self._voice_thread,
            self._speech_thread,
            self._telemetry_thread,
        )
        for thread in threads:
            if thread is not None:
                thread.requestInterruption()

        deadline = time.monotonic() + max(0, config.SHUTDOWN_GRACE_MS) / 1000.0
        for thread in threads:
            if thread is None or not thread.isRunning():
                continue
            remaining_ms = int(max(0.0, deadline - time.monotonic()) * 1000)
            if remaining_ms > 0:
                thread.wait(remaining_ms)
            if thread.isRunning():
                _retain_unfinished_thread(thread)

    def interrupt_speech(self, clear_queue: bool = True) -> None:
        """Cancel active TTS when supported and drop queued stale utterances."""
        if clear_queue:
            self._pending_speech.clear()
        thread = self._speech_thread
        if thread is not None:
            thread.requestInterruption()
            if thread.isRunning():
                self._stop_voice_output_if_supported()
        if not self._shutting_down:
            self._refresh_state()

    def _stop_voice_output_if_supported(self) -> None:
        stop = getattr(voice, "stop_speaking", None)
        if not callable(stop):
            return
        try:
            stop()
        except Exception as exc:
            if not self._shutting_down:
                self._append_log(f"Speech interrupt failed: {_error_text(exc)}", "WARNING")

    def _on_text_submitted(self, text: str) -> None:
        if self._shutting_down:
            return
        cleaned = str(text or "").strip()
        if not cleaned:
            return
        self.interrupt_speech(clear_queue=True)
        self._append_log(cleaned, "USER")
        self._pending_commands.append((cleaned, self.mode))
        self._start_next_command()

    def _start_next_command(self) -> None:
        if self._shutting_down:
            return
        if self._command_thread is None and self._pending_commands:
            text, mode = self._pending_commands.popleft()
            thread = CommandThread(text, mode, self)
            self._command_thread = thread
            thread.result_ready.connect(self._on_command_result)
            thread.failed.connect(self._on_command_error)
            thread.finished.connect(self._on_command_thread_finished)
            thread.start()
        self._refresh_state()

    def _on_command_result(self, result: dict) -> None:
        if self._shutting_down:
            return
        if not isinstance(result, dict):
            self._on_command_error("Invalid response from AI engine.")
            return

        reply = str(result.get("reply") or "").strip()
        engine = str(result.get("engine_used") or "").strip().upper()
        if engine not in _VALID_ENGINES:
            engine = self.mode if self.mode in _VALID_ENGINES else "LOCAL"
        self.hud.set_ai_mode(engine)

        action = result.get("action_taken")
        if reply:
            self._append_log(reply, "AASTRA")
            self._enqueue_speech(reply)
        if action:
            self._append_log(f"Action: {action}", "SYSTEM")
            QTimer.singleShot(0, self._poll_telemetry)
        if not reply and not action:
            self._append_log("No response from the AI engine.", "WARNING")

    def _on_command_error(self, message: str) -> None:
        if self._shutting_down:
            return
        self._append_log(f"AI engine error: {message}", "ERROR")

    def _on_command_thread_finished(self) -> None:
        thread = self.sender()
        self._command_thread = None
        if isinstance(thread, QObject):
            thread.deleteLater()
        if self._shutting_down:
            return
        self._start_next_command()

    def _on_voice_triggered(self) -> None:
        if self._shutting_down:
            return
        if self._voice_thread is not None:
            self._append_log("Voice capture already in progress.", "WARNING")
            return
        self.interrupt_speech(clear_queue=True)
        thread = VoiceThread(self)
        self._voice_thread = thread
        thread.transcribed.connect(self._on_voice_transcribed)
        thread.failed.connect(self._on_voice_error)
        thread.finished.connect(self._on_voice_thread_finished)
        thread.start()
        self._refresh_state()

    def _on_voice_transcribed(self, text: str) -> None:
        if self._shutting_down:
            return
        cleaned = str(text or "").strip()
        if not cleaned:
            self._append_log("No speech detected.", "WARNING")
            return
        self._on_text_submitted(cleaned)

    def _on_voice_error(self, message: str) -> None:
        if self._shutting_down:
            return
        self._append_log(f"Voice input error: {message}", "ERROR")

    def _on_voice_thread_finished(self) -> None:
        thread = self.sender()
        self._voice_thread = None
        if isinstance(thread, QObject):
            thread.deleteLater()
        if self._shutting_down:
            return
        self._refresh_state()

    def _on_mode_changed(self, mode: str) -> None:
        if self._shutting_down:
            return
        normalized = config.normalize_ai_mode(mode)
        self.interrupt_speech(clear_queue=True)
        self.mode = normalized
        self.hud.set_ai_mode(self.mode)
        self._append_log(f"AI mode selected: {self.mode}", "SYSTEM")

    def _enqueue_speech(self, text: str) -> None:
        if self._shutting_down:
            return
        cleaned = str(text or "").strip()
        if not cleaned:
            return
        self._pending_speech.append(cleaned)
        self._start_next_speech()

    def _start_next_speech(self) -> None:
        if self._shutting_down:
            return
        if self._speech_thread is None and self._pending_speech:
            text = self._pending_speech.popleft()
            thread = SpeechThread(text, self)
            self._speech_thread = thread
            thread.failed.connect(self._on_speech_error)
            thread.finished.connect(self._on_speech_thread_finished)
            thread.start()
        self._refresh_state()

    def _on_speech_error(self, message: str) -> None:
        if self._shutting_down:
            return
        self._append_log(f"Voice output error: {message}", "ERROR")

    def _on_speech_thread_finished(self) -> None:
        thread = self.sender()
        self._speech_thread = None
        if isinstance(thread, QObject):
            thread.deleteLater()
        if self._shutting_down:
            return
        self._start_next_speech()

    def _poll_telemetry(self) -> None:
        if self._shutting_down or self._telemetry_thread is not None:
            return
        thread = TelemetryThread(self)
        self._telemetry_thread = thread
        thread.telemetry_ready.connect(self._on_telemetry_ready)
        thread.alerts_ready.connect(self._on_alerts_ready)
        thread.cycle_finished.connect(self._on_telemetry_cycle_finished)
        thread.failed.connect(self._on_telemetry_error)
        thread.finished.connect(self._on_telemetry_thread_finished)
        thread.start()

    def _on_telemetry_ready(self, telemetry: dict) -> None:
        if self._shutting_down:
            return
        if isinstance(telemetry, dict):
            self.hud.update_telemetry(telemetry)

    def _on_alerts_ready(self, alerts: list) -> None:
        if self._shutting_down:
            return
        self.hud.show_low_stock_alerts(list(alerts) if alerts else [])

    def _on_telemetry_error(self, message: str) -> None:
        if self._shutting_down:
            return
        self._telemetry_success_streak = 0
        if message == self._last_telemetry_error:
            return
        self._last_telemetry_error = message
        self._append_log(message, "ERROR")

    def _on_telemetry_cycle_finished(self, ok: bool) -> None:
        if self._shutting_down:
            return
        if not ok:
            self._telemetry_success_streak = 0
            return
        reset_after = max(1, config.TELEMETRY_ERROR_RESET_AFTER)
        self._telemetry_success_streak = min(self._telemetry_success_streak + 1, reset_after)
        if self._telemetry_success_streak >= reset_after:
            self._last_telemetry_error = None

    def _on_telemetry_thread_finished(self) -> None:
        thread = self.sender()
        self._telemetry_thread = None
        if isinstance(thread, QObject):
            thread.deleteLater()

    def _refresh_state(self) -> None:
        if self._shutting_down:
            return
        if self._command_thread is not None or self._pending_commands:
            state = "THINKING"
        elif self._voice_thread is not None:
            state = "LISTENING"
        elif self._speech_thread is not None or self._pending_speech:
            state = "SPEAKING"
        else:
            state = "IDLE"
        self.hud.set_state(state)

    def _append_log(self, message: str, level: str = "INFO") -> None:
        if self._shutting_down:
            return
        self._log_adapter(str(message), str(level).upper())


def _env_flag(name: str) -> bool:
    return os.getenv(name, "").strip().lower() in {"1", "true", "yes", "on"}


def run_smoke_test() -> int:
    """Validate config, DB setup, and teammate interfaces without GUI or audio."""
    print(f"[{config.APP_NAME}] Dry run / smoke test")
    failures: list[str] = []
    checks = 0

    def check(ok: bool, label: str, detail: str = "") -> None:
        nonlocal checks
        checks += 1
        if ok:
            print(f"  [PASS] {label}")
            return
        suffix = f" ({detail})" if detail else ""
        print(f"  [FAIL] {label}{suffix}")
        failures.append(label if not detail else f"{label} ({detail})")

    warnings = config.validate_config(verbose=True)

    for name, expected in (
        ("OLLAMA_MODEL", "qwen3:4b"),
        ("OLLAMA_THINK", False),
        ("OLLAMA_KEEP_ALIVE", -1),
        ("OLLAMA_NUM_CTX", 4096),
    ):
        actual = getattr(config, name, None)
        check(actual == expected, f"config.{name}", f"expected {expected!r}, got {actual!r}")
    check(config.AI_MODE in config.VALID_AI_MODES, "config.AI_MODE", f"got {config.AI_MODE!r}")

    for module, label, names in (
        (brain, "brain", ("process_command",)),
        (voice, "voice", ("record_and_transcribe", "speak")),
        (tools, "tools", ("init_db", "get_system_telemetry", "get_low_stock_items")),
    ):
        for name in names:
            check(callable(getattr(module, name, None)), f"{label}.{name}()", "missing or not callable")

    check(inspect.isclass(AastraHUD), "ui.AastraHUD", "class missing")
    if inspect.isclass(AastraHUD):
        for name in _REQUIRED_HUD_SIGNALS:
            check(hasattr(AastraHUD, name), f"AastraHUD.{name}", "signal missing")
        for name in _REQUIRED_HUD_METHODS:
            check(callable(getattr(AastraHUD, name, None)), f"AastraHUD.{name}()", "missing or not callable")

    init_db = getattr(tools, "init_db", None)
    if callable(init_db):
        try:
            init_db()
        except Exception as exc:
            check(False, "tools.init_db() execution", _error_text(exc))
        else:
            check(True, "tools.init_db() execution")

    warning_suffix = f" with {len(warnings)} config warning(s)" if warnings else ""
    if failures:
        print(f"[{config.APP_NAME}] SMOKE TEST FAILED: {len(failures)} failure(s){warning_suffix}")
        return 1
    print(f"[{config.APP_NAME}] SMOKE TEST PASSED: {checks} check(s){warning_suffix}")
    return 0


def main(argv: list[str] | None = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    if "--dry-run" in args or _env_flag(config.SMOKE_TEST_ENV):
        return run_smoke_test()

    app = QApplication(sys.argv)
    app.setApplicationName(config.APP_NAME)
    app.setOrganizationName(config.APP_NAME)
    config.validate_config(verbose=True)

    try:
        tools.init_db()
    except Exception as exc:
        print(f"[{config.APP_NAME}] Database init failed: {_error_text(exc)}", file=sys.stderr)

    hud = AastraHUD()
    controller = AastraController(hud)
    app.aboutToQuit.connect(controller.shutdown)
    hud.show()
    controller.start()
    try:
        return app.exec()
    finally:
        controller.shutdown()


if __name__ == "__main__":
    raise SystemExit(main())
