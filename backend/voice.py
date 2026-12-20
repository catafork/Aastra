import asyncio
from collections import deque
import io
import json
import math
import queue
import re
import sys
import threading
import time
import wave
from pathlib import Path
from typing import Any, Callable

# Import config FIRST so Windows CUDA/cuDNN DLL directories are registered
# before faster_whisper / ctranslate2 loads native binaries.
try:
    from . import config, deepgram_client
except ImportError:
    import config
    import deepgram_client

import numpy as np
import sounddevice as sd
from faster_whisper import WhisperModel

try:
    from scipy.signal import resample_poly as _scipy_resample_poly
except ImportError:
    _scipy_resample_poly = None

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

try:
    from deepfilter_stream import DeepFilterModel
except ImportError:
    DeepFilterModel = None

try:
    from piper_tts import PiperVoice
except ImportError:
    try:
        from piper import PiperVoice
    except ImportError:
        from piper.voice import PiperVoice


_DEVANAGARI_RE = re.compile(r"[\u0900-\u097F]")
_DEVANAGARI_LANG_GROUP = ("ne", "hi", "mr", "sa")
_UNSET = object()

_EN_WORD_RE = re.compile(r"\b(english|inglish|angrezi|angreji|eng)\b", re.IGNORECASE)
_NE_WORD_RE = re.compile(r"\b(nepali|nepal)\b", re.IGNORECASE)
_EN_DEVANAGARI_TERMS = ("अंग्रेजी", "अङ्ग्रेजी", "इङ्लिस", "इंग्लिश", "इंगलिस", "इङ्गलिश")
_NE_DEVANAGARI_TERMS = ("नेपाली", "नेपाल")

# Wake-word matching ("Hey Astra", "Hey Aastra", "Hi Astra", "Aastra", "अरे आस्त्रा",
# "हे आस्त्रा", "अस्त्रा", "आस्ट्रा", "यास्ता", ...). Works for both English and
# Nepali speech, including common Nepali STT spellings of "Hey Astra".
_WAKE_WORD_RE = re.compile(
    r"(?:^|[\s,.:;!?।])"
    r"(?:(?:hey|hi|hello|ok|okay|yo|arya|हे|हेइ|हेलो|है|हैलो|हाय|हरे|हारे|अरे|अर्य|या|यी|ये|ए|ऐ|ओइ|ओए)\s*)?"
    r"(?:a?astr[ao]a?|a?asthra|a?yastraa?|austra|ostra|"
    r"आस्त्रा?|अस्त्रा?|आस्ट्रा?|अस्ट्रा?|आष्ट्रा?|अष्ट्रा?|एस्त्रा?|एस्ट्रा?|"
    r"एओस्ट्रा?|एओस्त्रा?|ओस्ट्रा?|ओस्त्रा?|यास्ता?|यास्तो|याँस्ता?|याँस्तो|"
    r"यास्टा?|यास्टो|आष्टा(?:हरू)?|अस्टर|आस्टर)"
    r"(?=[\s,.:;!?।]|$)",
    re.IGNORECASE,
)
_SLEEP_PHRASE_RE = re.compile(
    r"\b(?:go\s+to\s+sleep|stop\s+listening|sleep\s+(?:now|aa?stra)|close\s+(?:the\s+)?mic|mute\s+yourself|turn\s+off\s+mic)\b",
    re.IGNORECASE,
)

LANGUAGE_LABELS = {"en": "English", "ne": "Nepali"}

_DEEPGRAM_TRANSIENT_ERRORS = {
    "MAXIMUM_SESSION_LENGTH_REACHED",
    "CLIENT_MESSAGE_TIMEOUT",
    "SERVER_GOING_AWAY",
    "INTERNAL_SERVER_ERROR",
    "ASR_CONNECTION_CLOSED",
    "ASR_DRIVER_TIMEOUT",
    "FAILED_TO_START_LISTENING",
}

_LANG_SWITCH_VERBS = (
    r"(?:speak|talk|reply|respond|answer|say|switch(?:\s+the)?(?:\s+language)?|"
    r"change(?:\s+the)?(?:\s+language)?|use|bol|bolo|bolnu|bolnus|kura|kar|karo)"
)
_LANG_SWITCH_TARGETS = {
    "ne": r"(?:nepali|nepalese|nepaali|nepali\s+language)",
    "en": r"(?:english|inglish|angreji|angrezi|angrejee|english\s+language)",
}


def _compile_lang_patterns(lang: str) -> tuple[re.Pattern[str], ...]:
    target = _LANG_SWITCH_TARGETS[lang]
    if lang == "ne":
        devanagari_target = r"(?:नेपालीमा|नेपाली|नेपालिमा|नेपाली\s*भाषा|नेपाली\s*भाषामा)"
    else:
        devanagari_target = (
            r"(?:अं?ग्?रे?य?ज़?ीमा?|अङ्?ग्?रे?य?ज़?ीमा?|"
            r"इं?ग्?लि?शमा?|इङ्?ग्?लि?शमा?|इं?ग्लिशमा?|इङ्गलिशमा?|इंगलिसमा?)"
        )
    devanagari_verbs = r"(?:बोल|बोल्नु|बोल्नुहोस्|बोल्नुस्|कुरा|गर|स्विच|बदल|चेन्ज|स्पिक|टक)"
    return (
        re.compile(
            _LANG_SWITCH_VERBS
            + r"\s+(?:in\s+|to\s+|into\s+)?(?:language\s+)?"
            + target
            + r"\b",
            re.IGNORECASE,
        ),
        re.compile(
            r"\b"
            + target
            + r"\s+(?:ma|me|mai|language|bhasha|bhasa|bol|bolo|bolnu|bolnus|kura|gar)\b",
            re.IGNORECASE,
        ),
        re.compile(devanagari_target + r"[\s\S]{0,16}?" + devanagari_verbs),
        re.compile(devanagari_verbs + r"[\s\S]{0,16}?" + devanagari_target),
    )


_LANG_SWITCH_PATTERNS = {lang: _compile_lang_patterns(lang) for lang in ("ne", "en")}

_LANG_SWITCH_BLOCKERS = re.compile(
    r"\b(?:sale|sales|sold|sell|selling|buy|bought|purchase|stock|price|item|items|product|"
    r"products|customer|customers|party|parties|ledger|expense|expenses|income|return|returns|"
    r"record|add|remove|delete|amount|rupees|rs|total|summary|today|yesterday|week|month|report|"
    r"list|show|check|find|search|what|how|when|who|which|where|why|hello|hi|hey|mark|star|"
    r"favorite|favourite)\b",
    re.IGNORECASE,
)
_LANG_WORDS_NE = {"nepali", "nepalese", "nepaali", "नेपाली", "नेपालीमा"}
_LANG_WORDS_EN = {
    "english",
    "inglish",
    "angreji",
    "angrezi",
    "angrejee",
    "अंग्रेजी",
    "अङ्ग्रेजी",
    "इंग्लिश",
    "इंग्लिस",
    "इङ्लिस",
}


def _short_utterance_lang_target(raw: str) -> str | None:
    """Tolerate ASR garble on short commands like 'Beak Nepali' / 'Nepali'."""
    words = re.findall(r"[A-Za-z\u0900-\u097F]+", raw.lower())
    if not words or len(words) > 4:
        return None
    if _LANG_SWITCH_BLOCKERS.search(raw):
        return None
    last_target: str | None = None
    for word in words:
        if word in _LANG_WORDS_NE:
            last_target = "ne"
        elif word in _LANG_WORDS_EN:
            last_target = "en"
    return last_target


def detect_language_switch_command(text: str) -> str | None:
    """Return 'en' or 'ne' when the text asks the assistant to switch speaking language."""
    raw = (text or "").strip()
    if not raw:
        return None
    matches: dict[str, int] = {}
    for lang, patterns in _LANG_SWITCH_PATTERNS.items():
        ends = [m.end() for p in patterns for m in p.finditer(raw)]
        if ends:
            matches[lang] = max(ends)
    if not matches:
        return _short_utterance_lang_target(raw)
    if len(matches) == 1:
        return next(iter(matches))
    return "ne" if matches.get("ne", -1) >= matches.get("en", -1) else "en"


def detect_wake_word(text: str) -> tuple[bool, str]:
    """Check if utterance contains the wake word ('Hey Astra' / 'Aastra').

    Returns (detected, remaining_command_text).
    """
    raw = (text or "").strip()
    if not raw:
        return False, ""

    match = _WAKE_WORD_RE.search(raw)
    if not match:
        return False, ""

    # Everything after the wake phrase is treated as the spoken command
    tail = raw[match.end():].lstrip(" ,.:;!?-–—।")
    if tail:
        return True, tail.strip()

    # If user said something before the wake word (e.g. "what time is it hey astra")
    head = raw[:match.start()].rstrip(" ,.:;!?-–—।")
    return True, head.strip()


def is_sleep_command(text: str) -> bool:
    """Return True if the user explicitly asked AASTRA to stop listening / sleep."""
    return bool(_SLEEP_PHRASE_RE.search((text or "").strip()))


def resolve_input_device() -> tuple[int | None, str, bool]:
    """Select the highest-priority available microphone (Windows MME priority; default on Linux/macOS)."""
    try:
        devices = sd.query_devices()
        host_apis = sd.query_hostapis()
    except Exception:
        return None, "unavailable", False

    if sys.platform == "win32":
        for needle in config.MIC_PRIORITY:
            for idx, dev in enumerate(devices):
                if (
                    dev["max_input_channels"] > 0
                    and host_apis[dev["hostapi"]]["name"] == "MME"
                    and needle.lower() in dev["name"].lower()
                ):
                    is_broadcast = "nvidia broadcast" in dev["name"].lower()
                    return idx, dev["name"], is_broadcast

    try:
        default_in = sd.default.device[0]
        if default_in is not None and 0 <= int(default_in) < len(devices):
            dev = devices[int(default_in)]
            if dev["max_input_channels"] > 0:
                return None, str(dev["name"]), False
    except Exception:
        pass

    return None, "system default", False


def _resolve_stream_samplerate(
    target_rate: int,
    *,
    is_input: bool,
    device: int | None = None,
    channels: int = 1,
    dtype: str = "int16",
) -> int:
    """Return target_rate if supported by PortAudio, else the closest supported device rate."""
    checker = sd.check_input_settings if is_input else sd.check_output_settings
    candidates: list[int] = [int(target_rate)]
    for fallback in (48000, 44100, 32000, 24000, 16000):
        if fallback not in candidates:
            candidates.append(fallback)
    try:
        dev_info = sd.query_devices(device, "input" if is_input else "output")
        default_sr = int(round(float(dev_info.get("default_samplerate") or 0)))
        if default_sr > 0 and default_sr not in candidates:
            candidates.append(default_sr)
    except Exception:
        pass

    for rate in candidates:
        try:
            checker(device=device, channels=channels, dtype=dtype, samplerate=rate)
            return rate
        except Exception:
            continue
    return int(target_rate)


def _resample_f32(audio: np.ndarray, src_rate: int, dst_rate: int) -> np.ndarray:
    """Resample 1D float32 audio cleanly when hardware rate differs from target rate."""
    if audio.size == 0 or src_rate == dst_rate or src_rate <= 0 or dst_rate <= 0:
        return audio.astype(np.float32, copy=False)
    arr = np.asarray(audio, dtype=np.float32).reshape(-1)
    if _scipy_resample_poly is not None:
        g = math.gcd(int(src_rate), int(dst_rate))
        up = int(dst_rate) // g
        down = int(src_rate) // g
        return np.asarray(_scipy_resample_poly(arr, up, down), dtype=np.float32)
    dst_len = max(1, int(round(arr.size * float(dst_rate) / float(src_rate))))
    x_old = np.linspace(0.0, 1.0, num=arr.size, endpoint=False)
    x_new = np.linspace(0.0, 1.0, num=dst_len, endpoint=False)
    return np.interp(x_new, x_old, arr).astype(np.float32)


def _resample_pcm16_bytes(pcm: bytes, src_rate: int, dst_rate: int) -> bytes:
    """Resample mono little-endian int16 PCM bytes between sample rates."""
    if not pcm or src_rate == dst_rate:
        return pcm
    usable = len(pcm) - (len(pcm) % 2)
    if usable <= 0:
        return b""
    f32 = np.frombuffer(pcm[:usable], dtype="<i2").astype(np.float32) / 32768.0
    resampled = _resample_f32(f32, src_rate, dst_rate)
    return (np.clip(resampled, -1.0, 1.0) * 32767.0).astype("<i2").tobytes()


def detect_text_language(text: str) -> str:
    """Return 'ne' if text contains Devanagari characters, otherwise 'en'."""
    return "ne" if _DEVANAGARI_RE.search(text or "") else "en"


def parse_language_choice(raw: str) -> str | None:
    """Parse spoken or typed language selection into 'en', 'ne', or None."""
    text = (raw or "").strip()
    if not text:
        return None

    low = text.lower()
    if low in ("1", "en", "eng", "english"):
        return "en"
    if low in ("2", "ne", "nep", "nepali", "नेपाली"):
        return "ne"

    has_en = bool(_EN_WORD_RE.search(low)) or any(term in text for term in _EN_DEVANAGARI_TERMS)
    has_ne = bool(_NE_WORD_RE.search(low)) or any(term in text for term in _NE_DEVANAGARI_TERMS)

    if has_en and not has_ne:
        return "en"
    if has_ne and not has_en:
        return "ne"
    return None


def _encode_wav_bytes(audio: np.ndarray, sample_rate: int) -> bytes:
    """Encode mono float32 audio [-1.0, 1.0] to 16-bit PCM WAV bytes in memory."""
    pcm16 = (np.clip(audio, -1.0, 1.0) * 32767.0).astype("<i2")
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        wf.writeframes(pcm16.tobytes())
    return buf.getvalue()


def _decode_audio_bytes(raw_bytes: bytes, default_rate: int = 24000) -> tuple[np.ndarray, int]:
    """Decode WAV (RIFF) bytes or raw 16-bit little-endian PCM bytes to float32."""
    if raw_bytes[:4] == b"RIFF":
        with wave.open(io.BytesIO(raw_bytes), "rb") as wf:
            channels = wf.getnchannels()
            sample_rate = wf.getframerate()
            sampwidth = wf.getsampwidth()
            frames = wf.readframes(wf.getnframes())

        if sampwidth == 2:
            arr = np.frombuffer(frames, dtype="<i2").astype(np.float32) / 32768.0
        elif sampwidth == 4:
            arr = np.frombuffer(frames, dtype="<i4").astype(np.float32) / 2147483648.0
        else:
            arr = (np.frombuffer(frames, dtype=np.uint8).astype(np.float32) - 128.0) / 128.0

        if channels > 1:
            arr = arr.reshape(-1, channels)
        return arr, sample_rate

    arr = np.frombuffer(raw_bytes, dtype="<i2").astype(np.float32) / 32768.0
    return arr, default_rate


def _float32_to_pcm16_bytes(audio: np.ndarray) -> bytes:
    """Convert mono float32 [-1.0, 1.0] array to raw 16-bit little-endian PCM bytes."""
    if audio.size == 0:
        return b""
    return (np.clip(audio, -1.0, 1.0) * 32767.0).astype("<i2").tobytes()


class PcmPlayer:
    """Dedicated background thread for gapless, interruptible 24 kHz 16-bit mono PCM playback."""

    def __init__(self, sample_rate: int = config.CLOUD_LIVE_OUT_RATE):
        self.sample_rate = sample_rate
        self._q: queue.Queue[bytes | None] = queue.Queue()
        self._carry = b""
        self._lock = threading.Lock()
        self._stream: sd.RawOutputStream | None = None
        self._aborted = threading.Event()
        self._closed = False
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()

    def _run(self) -> None:
        hw_rate = _resolve_stream_samplerate(
            self.sample_rate, is_input=False, channels=1, dtype="int16"
        )
        try:
            stream = sd.RawOutputStream(samplerate=hw_rate, channels=1, dtype="int16")
            with self._lock:
                self._stream = stream
            stream.start()
        except Exception as exc:
            print(f"[voice] Audio output unavailable ({exc}); continuing without speaker playback.")
            self._aborted.set()
            self.clear()
            return

        if hw_rate != self.sample_rate:
            print(f"[voice] Speaker output resampling {self.sample_rate}Hz -> {hw_rate}Hz.")

        try:
            while True:
                item = self._q.get()
                try:
                    if item is None:
                        return
                    if self._aborted.is_set():
                        self._carry = b""
                        continue
                    data = self._carry + item
                    rem = len(data) % 2
                    if rem:
                        self._carry = data[-rem:]
                        data = data[:-rem]
                    else:
                        self._carry = b""
                    if data and not self._aborted.is_set():
                        out_data = (
                            _resample_pcm16_bytes(data, self.sample_rate, hw_rate)
                            if hw_rate != self.sample_rate
                            else data
                        )
                        if out_data:
                            stream.write(out_data)
                except Exception:
                    # Stream was likely aborted while writing
                    if self._aborted.is_set():
                        continue
                finally:
                    self._q.task_done()
        finally:
            with self._lock:
                self._stream = None
            try:
                if self._aborted.is_set():
                    stream.abort()
                else:
                    stream.stop()
            except Exception:
                pass
            try:
                stream.close()
            except Exception:
                pass

    def push(self, pcm: bytes) -> None:
        if pcm and not self._aborted.is_set() and not self._closed:
            self._q.put(pcm)

    def clear(self) -> None:
        """Drop queued audio immediately (used on barge-in/interruption)."""
        self._carry = b""
        while True:
            try:
                item = self._q.get_nowait()
                self._q.task_done()
                if item is None:
                    # Keep shutdown sentinel
                    self._q.put(None)
                    break
            except queue.Empty:
                break

    def abort(self) -> None:
        """Stop playback immediately and drop all buffered audio."""
        self._aborted.set()
        self.clear()
        with self._lock:
            stream = self._stream
        if stream is not None:
            try:
                stream.abort()
            except Exception:
                pass

    def wait_drained(self, stop_event: threading.Event | None = None) -> None:
        while not self._q.empty() or getattr(self._q, "unfinished_tasks", 0) > 0:
            if self._aborted.is_set() or (stop_event is not None and stop_event.is_set()):
                self.clear()
                return
            time.sleep(0.03)

    def close(self) -> None:
        self._closed = True
        self._aborted.set()
        self.clear()
        with self._lock:
            stream = self._stream
        if stream is not None:
            try:
                stream.abort()
            except Exception:
                pass
        self._q.put(None)
        self._thread.join(timeout=2.0)


def _play_audio_interruptible(
    audio: np.ndarray,
    sample_rate: int,
    stop_event: threading.Event | None = None,
) -> bool:
    """Play numpy audio and abort immediately if stop_event is set.

    Returns True if playback finished normally, False if interrupted.
    """
    if audio.size == 0:
        return True
    if stop_event is not None and stop_event.is_set():
        return False

    try:
        sd.stop()
        channels = audio.shape[1] if audio.ndim > 1 else 1
        play_rate = _resolve_stream_samplerate(
            sample_rate, is_input=False, channels=channels, dtype="float32"
        )
        play_audio = audio
        if play_rate != sample_rate and channels == 1:
            play_audio = _resample_f32(audio, sample_rate, play_rate)
        sd.play(play_audio, samplerate=play_rate, blocking=False)
        duration = float(play_audio.shape[0]) / float(max(1, play_rate))
        deadline = time.monotonic() + duration + 0.5
        while time.monotonic() < deadline:
            if stop_event is not None and stop_event.is_set():
                sd.stop()
                return False
            try:
                stream = sd.get_stream()
                if stream is None or not stream.active:
                    return True
            except Exception:
                return True
            time.sleep(0.025)
        return True
    except Exception:
        try:
            sd.stop()
        except Exception:
            pass
        return False


class AastraVoice:
    def __init__(
        self,
        mode: str | None = None,
        language: str | None = None,
        require_wake_word: bool | None = None,
    ):
        self.mode = (mode or config.AASTRA_MODE).strip().lower()
        if self.mode not in ("cloud", "local"):
            self.mode = "cloud"
        self.sample_rate = config.SAMPLE_RATE
        self.supported_languages = ("en", "ne")

        self.require_wake_word: bool = (
            config.WAKE_WORD_ENABLED if require_wake_word is None else bool(require_wake_word)
        )
        self._wake_lock = threading.Lock()
        self._awake: bool = not self.require_wake_word
        self._awake_until: float = float("inf") if not self.require_wake_word else 0.0
        self._active_player: PcmPlayer | None = None

        initial_lang = (language or config.DEFAULT_LANGUAGE or "").strip().lower()
        self.language: str | None = initial_lang if initial_lang in self.supported_languages else None

        self.mic_id, self.mic_name, self.using_nvidia_broadcast = resolve_input_device()
        print(
            f"[voice] Mode: {self.mode.upper()} | Mic: {self.mic_id} ({self.mic_name}) "
            f"| NVIDIA Broadcast: {self.using_nvidia_broadcast}"
        )

        self._df_model = None
        self._df_stream = None
        if not self.using_nvidia_broadcast:
            if DeepFilterModel is not None:
                try:
                    print("[voice] Loading DeepFilterNet3 for physical mic...")
                    self._df_model = DeepFilterModel()
                    self._df_stream = self._df_model.new_stream(
                        atten_lim_db=config.DEEPFILTER_ATTEN_LIM_DB
                    )
                except Exception as exc:
                    print(f"[voice] Warning: DeepFilterNet3 unavailable ({exc}); continuing without local denoiser.")
                    self._df_model = None
                    self._df_stream = None
            else:
                print("[voice] Warning: deepfilter-stream not installed; running without local denoiser.")

        self.start_threshold = config.VAD_RMS_THRESHOLD
        self.continue_threshold = config.VAD_RMS_THRESHOLD * 0.70
        if config.AUTO_CALIBRATE_MIC:
            self.calibrate_noise_floor()

        self._active_live_ws = None
        self._active_live_loop: asyncio.AbstractEventLoop | None = None
        self._active_piper_stop: threading.Event | None = None
        self._language_listener: Callable[[str], None] | None = None
        self._pending_lang_ack: tuple[str, str] | None = None
        self._pending_wake_text: str | None = None
        self._local_stt: WhisperModel | None = None
        self._local_stt_lock = threading.Lock()
        self.whisper_device: str = config.LOCAL_STT_DEVICE
        self.whisper_compute: str = config.LOCAL_STT_COMPUTE_GPU
        self._piper_voices: dict[str, PiperVoice] = {}
        self.last_stats: dict[str, float | str] = {}

        if self.mode == "cloud":
            if config.DEEPGRAM_API_KEY:
                print(
                    f"[voice] Cloud Live ready | Engine=Deepgram Voice Agent "
                    f"| LLM={config.DEEPGRAM_LLM_PROVIDER}/{config.DEEPGRAM_LLM_MODEL} "
                    f"| Voice={config.DEEPGRAM_TTS_MODEL_EN} | Pause={config.CLOUD_LIVE_SILENCE_SEC}s"
                )
            else:
                print("[voice] Warning: DEEPGRAM_API_KEY not set. Will fall back to Local Mode.")
        else:
            self._get_local_stt()

    def _live_system_prompt(self, target_lang: str) -> str:
        if target_lang == "ne":
            return (
                "You are AASTRA, a fast, helpful voice assistant for a small business ledger "
                "and inventory app. "
                "The user has locked the conversation language to Nepali. "
                "Always interpret ambiguous words as Nepali (or Nepali-English technical terms) "
                "and always reply naturally in Nepali (Devanagari script) in 1 to 2 concise spoken sentences. "
                "Use the tools to answer questions about sales summaries, stock, ledger entries, and "
                "customers, and to record transactions, stock changes, or favorites when asked. "
                "When logging a Purchase, pass item_name and units to record_ledger_entry so the "
                "purchased item is added to stock automatically; do not also call update_inventory_stock "
                "for the same purchase. "
                "Do not use markdown, lists, or emojis."
            )
        return (
            "You are AASTRA, a fast, helpful voice assistant for a small business ledger "
            "and inventory app. "
            "The user has locked the conversation language to English. "
            "Always interpret ambiguous words as English and always reply naturally in English "
            "in 1 to 2 concise spoken sentences. "
            "Use the tools to answer questions about sales summaries, stock, ledger entries, and "
            "customers, and to record transactions, stock changes, or favorites when asked. "
            "When logging a Purchase, pass item_name and units to record_ledger_entry so the "
            "purchased item is added to stock automatically; do not also call update_inventory_stock "
            "for the same purchase. "
            "Do not use markdown, lists, or emojis."
        )

    # -------------------------------------------------------------------------
    # Mode, Language & Live Tool Hot-Updates
    # -------------------------------------------------------------------------
    def set_mode(self, mode: str) -> None:
        mode = mode.strip().lower()
        if mode not in ("local", "cloud"):
            raise ValueError("Mode must be 'local' or 'cloud'")
        self.mode = mode
        print(f"[voice] Switched mode to: {self.mode.upper()}")

    def set_language(self, lang: str) -> None:
        lang = lang.strip().lower()
        if lang not in self.supported_languages:
            raise ValueError("Language must be 'en' or 'ne'")
        self.language = lang
        print(f"[voice] Language locked to: {LANGUAGE_LABELS[lang]} ({lang})")

        self._request_live_reconnect()

    def sync_live_tools(self) -> None:
        """Reconnect an active Voice Agent session so updated tool declarations apply."""
        self._request_live_reconnect()

    def _request_live_reconnect(self) -> None:
        ws = self._active_live_ws
        loop = self._active_live_loop
        if ws is None or loop is None or loop.is_closed():
            return
        try:
            asyncio.run_coroutine_threadsafe(ws.close(), loop).result(timeout=3.0)
        except Exception as exc:
            print(f"[voice] Live reconnect request skipped ({exc}).")

    def check_language_switch(self, text: str) -> str | None:
        """Switch speaking language when a voice/typed command asks for it."""
        if not config.ENABLE_VOICE_LANG_SWITCH:
            return None
        target = detect_language_switch_command(text)
        if not target or target == (self.language or "en"):
            return None
        self.language = target
        print(f"[voice] Language switched to: {LANGUAGE_LABELS[target]} ({target})")
        listener = self._language_listener
        if listener is not None:
            try:
                listener(target)
            except Exception as exc:
                print(f"[voice] Language listener error: {exc}")
        return target

    def _speak_safe(self, text: str, lang: str) -> None:
        try:
            self.speak(text, lang=lang)
        except Exception as exc:
            print(f"[voice] (TTS prompt skipped: {exc})")

    def select_language_by_voice(
        self,
        on_status: Callable[[str], None] | None = None,
        max_attempts: int | None = None,
    ) -> str | None:
        max_attempts = max_attempts or config.VOICE_SELECT_MAX_ATTEMPTS
        print("\n[voice] Voice language selection: say 'English' or 'Nepali'.")

        for attempt in range(1, max_attempts + 1):
            self._speak_safe("Please say English or Nepali.", lang="en")
            audio = self.record_until_silence(
                silence_seconds=config.VOICE_SELECT_SILENCE_SEC,
                start_timeout_seconds=8.0,
                max_speech_seconds=5.0,
                on_status=on_status,
            )
            if audio.size == 0:
                print(f"[voice] Attempt {attempt}/{max_attempts}: no speech detected.")
                continue

            if on_status:
                on_status("Detecting language choice...")

            heard, _ = self.transcribe(audio, language=None)
            chosen = parse_language_choice(heard)
            print(f"[voice] Heard for selection: {heard!r} -> {chosen or 'unclear'}")

            if chosen in self.supported_languages:
                self.set_language(chosen)
                confirm_msg = "English selected." if chosen == "en" else "नेपाली छानियो।"
                self._speak_safe(confirm_msg, lang=chosen)
                return chosen

            print(
                f"[voice] Attempt {attempt}/{max_attempts}: didn't catch 'English' or 'Nepali'."
            )

        return None

    def select_language_interactive(
        self,
        on_status: Callable[[str], None] | None = None,
    ) -> str:
        print("\nChoose AASTRA language:")
        print("  [1] English (en)")
        print("  [2] Nepali  (ne)")
        print("  [v] Choose by voice (say 'English' or 'Nepali')  [default on Enter]")

        while True:
            try:
                raw = input("Enter choice (1/2/en/ne/v): ").strip()
            except EOFError:
                print("[voice] No interactive input available; defaulting to English (en).")
                self.set_language("en")
                return "en"

            low = raw.lower()
            if low in ("", "v", "voice"):
                chosen = self.select_language_by_voice(on_status=on_status)
                if chosen:
                    return chosen
                print("[voice] Voice selection unclear — pick directly from the CLI below.")
                continue

            chosen = parse_language_choice(raw)
            if chosen:
                self.set_language(chosen)
                return chosen

            print("Please enter 1 (en), 2 (ne), or v (voice).")

    # -------------------------------------------------------------------------
    # Mic Calibration, Denoising Helpers & Turn-Based Recording
    # -------------------------------------------------------------------------
    def calibrate_noise_floor(self, duration_sec: float = 0.4) -> None:
        block_sec = 0.05
        hw_rate = _resolve_stream_samplerate(
            self.sample_rate,
            is_input=True,
            device=self.mic_id,
            channels=1,
            dtype="float32",
        )
        block_size = int(hw_rate * block_sec)
        trim_blocks = int(config.TRIM_START_SECONDS / block_sec)
        sample_blocks = max(4, int(duration_sec / block_sec))
        rms_samples: list[float] = []

        try:
            with sd.InputStream(
                samplerate=hw_rate,
                channels=1,
                dtype="float32",
                device=self.mic_id,
                blocksize=block_size,
            ) as stream:
                for idx in range(trim_blocks + sample_blocks):
                    data, _ = stream.read(block_size)
                    if idx < trim_blocks:
                        continue
                    chunk = data[:, 0]
                    rms_samples.append(float(np.sqrt(np.mean(chunk * chunk))))
        except Exception as exc:
            print(f"[voice] Mic calibration skipped ({exc}).")
            return

        if rms_samples:
            floor = float(np.median(rms_samples))
            self.start_threshold = min(0.06, max(config.VAD_RMS_THRESHOLD, floor * 3.0))
            self.continue_threshold = min(0.045, max(config.VAD_RMS_THRESHOLD * 0.70, floor * 2.0))
            print(
                f"[voice] Mic floor={floor:.4f} | Start>{self.start_threshold:.4f} "
                f"| Pause<{self.continue_threshold:.4f}"
            )

    def set_require_wake_word(self, required: bool) -> None:
        self.require_wake_word = bool(required)
        with self._wake_lock:
            if not self.require_wake_word:
                self._awake = True
                self._awake_until = float("inf")
            else:
                self._awake = False
                self._awake_until = 0.0

    @property
    def is_awake(self) -> bool:
        with self._wake_lock:
            if not self.require_wake_word:
                return True
            if self._awake and time.monotonic() > self._awake_until:
                self._awake = False
            return self._awake

    def wake(self, duration_sec: float | None = None) -> None:
        timeout = float(
            config.WAKE_ACTIVE_TIMEOUT_SEC if duration_sec is None else duration_sec
        )
        with self._wake_lock:
            self._awake = True
            self._awake_until = (
                float("inf") if not self.require_wake_word else time.monotonic() + max(5.0, timeout)
            )

    def _refresh_wake_window(self) -> None:
        with self._wake_lock:
            if self._awake and self.require_wake_word:
                self._awake_until = time.monotonic() + max(5.0, float(config.WAKE_ACTIVE_TIMEOUT_SEC))

    def sleep(self) -> None:
        with self._wake_lock:
            self._awake = False
            self._awake_until = 0.0
        self.interrupt_playback()

    def set_pending_wake_text(self, text: str | None) -> None:
        """Queue the command that followed a hands-free wake phrase ("" for just the wake phrase)."""
        with self._wake_lock:
            self._pending_wake_text = text

    def _consume_pending_wake_text(self) -> str | None:
        with self._wake_lock:
            pending = self._pending_wake_text
            self._pending_wake_text = None
            return pending

    def interrupt_playback(self) -> None:
        """Immediately halt any active cloud/local audio playback."""
        player = self._active_player
        if player is not None:
            player.abort()
        piper_stop = self._active_piper_stop
        if piper_stop is not None:
            piper_stop.set()
        try:
            sd.stop()
        except Exception:
            pass

    def _denoise_live_chunk(self, pcm_f32: np.ndarray) -> np.ndarray:
        if self.using_nvidia_broadcast or self._df_stream is None or pcm_f32.size == 0:
            return pcm_f32
        try:
            return np.asarray(
                self._df_stream.process(pcm_f32, sr=config.CLOUD_LIVE_IN_RATE),
                dtype=np.float32,
            ).reshape(-1)
        except Exception as exc:
            print(f"[voice] Denoiser error ({exc}); bypassing denoiser.")
            return pcm_f32

    def _flush_and_reset_denoiser(self) -> np.ndarray:
        if self.using_nvidia_broadcast or self._df_stream is None:
            return np.array([], dtype=np.float32)
        try:
            tail = np.asarray(self._df_stream.flush(), dtype=np.float32).reshape(-1)
            self._df_stream.reset()
            return tail
        except Exception:
            try:
                self._df_stream.reset()
            except Exception:
                pass
            return np.array([], dtype=np.float32)

    def record_until_silence(
        self,
        max_speech_seconds: float | None = None,
        start_timeout_seconds: float | None = None,
        silence_seconds: float | None = None,
        on_status: Callable[[str], None] | None = None,
        stop_event: threading.Event | None = None,
    ) -> np.ndarray:
        max_speech_seconds = max_speech_seconds or config.MAX_SPEECH_SECONDS
        start_timeout_seconds = start_timeout_seconds or config.SPEECH_START_TIMEOUT_SEC
        silence_seconds = silence_seconds or config.SILENCE_DURATION_SEC

        block_sec = 0.05
        hw_rate = _resolve_stream_samplerate(
            self.sample_rate,
            is_input=True,
            device=self.mic_id,
            channels=1,
            dtype="float32",
        )
        block_size = int(hw_rate * block_sec)
        trim_blocks = int(config.TRIM_START_SECONDS / block_sec)
        pre_roll_blocks = max(1, int(config.PRE_ROLL_SECONDS / block_sec))
        start_timeout_blocks = int(start_timeout_seconds / block_sec)
        max_speech_blocks = int(max_speech_seconds / block_sec)
        silence_blocks_needed = max(4, int(round(silence_seconds / block_sec)))
        tail_keep_blocks = max(2, int(round(config.TAIL_KEEP_SECONDS / block_sec)))
        min_speech_blocks = max(2, int(config.MIN_SPEECH_SECONDS / block_sec))

        pre_roll: deque[np.ndarray] = deque(maxlen=pre_roll_blocks)
        captured: list[np.ndarray] = []
        speech_started = False
        wait_blocks = 0
        speech_blocks = 0
        active_speech_blocks = 0
        silent_blocks = 0

        with sd.InputStream(
            samplerate=hw_rate,
            channels=1,
            dtype="float32",
            device=self.mic_id,
            blocksize=block_size,
        ) as stream:
            for _ in range(trim_blocks):
                if stop_event and stop_event.is_set():
                    return np.array([], dtype=np.float32)
                stream.read(block_size)

            if on_status:
                on_status("Listening...")

            while not (stop_event and stop_event.is_set()):
                data, _overflowed = stream.read(block_size)
                chunk = data[:, 0].copy()
                rms = float(np.sqrt(np.mean(chunk * chunk)))

                if not speech_started:
                    pre_roll.append(chunk)
                    wait_blocks += 1
                    if rms >= self.start_threshold:
                        speech_started = True
                        active_speech_blocks = 1
                        speech_blocks = 1
                        captured.extend(pre_roll)
                        if on_status:
                            on_status("Hearing speech...")
                    elif wait_blocks >= start_timeout_blocks:
                        break
                else:
                    captured.append(chunk)
                    speech_blocks += 1

                    if rms >= self.continue_threshold:
                        active_speech_blocks += 1
                        silent_blocks = 0
                    else:
                        silent_blocks += 1
                        if silent_blocks >= silence_blocks_needed:
                            break

                    if speech_blocks >= max_speech_blocks:
                        break

        if (stop_event and stop_event.is_set()) or not captured or active_speech_blocks < min_speech_blocks:
            return np.array([], dtype=np.float32)

        trim_tail = max(0, silent_blocks - tail_keep_blocks)
        if trim_tail > 0 and len(captured) > trim_tail:
            captured = captured[:-trim_tail]

        audio = np.concatenate(captured).astype(np.float32)
        if hw_rate != self.sample_rate:
            audio = _resample_f32(audio, hw_rate, self.sample_rate)
        self.last_stats["audio_sec"] = round(audio.size / self.sample_rate, 2)
        return self.clean_audio(audio, already_trimmed=True)

    def clean_audio(self, audio: np.ndarray, already_trimmed: bool = False) -> np.ndarray:
        if audio.size == 0:
            return audio

        if not already_trimmed:
            trim_samples = int(config.TRIM_START_SECONDS * self.sample_rate)
            if audio.size > trim_samples + 1600:
                audio = audio[trim_samples:]

        if self.using_nvidia_broadcast or self._df_stream is None:
            return audio.astype(np.float32, copy=False)

        padded = np.concatenate([audio.astype(np.float32), np.zeros(1600, dtype=np.float32)])
        clean = np.asarray(
            self._df_stream.process(padded, sr=self.sample_rate), dtype=np.float32
        ).reshape(-1)
        self._df_stream.reset()
        return clean

    # -------------------------------------------------------------------------
    # Cloud Main: Deepgram Voice Agent (Real-Time Bidirectional WebSocket + Tools)
    # -------------------------------------------------------------------------
    async def _run_live_async(
        self,
        on_status: Callable[[str], None] | None = None,
        on_turn: Callable[[str, str, str, float], None] | None = None,
        on_tool_call: Callable[[str, dict[str, Any], dict[str, Any]], None] | None = None,
        on_language_change: Callable[[str], None] | None = None,
        tools: Any = None,
        stop_event: threading.Event | None = None,
    ) -> bool:
        """Run a persistent Deepgram Voice Agent session. Returns False if Cloud fails (triggers local fallback)."""
        if not config.DEEPGRAM_API_KEY:
            print("[live] DEEPGRAM_API_KEY not configured — switching to Local Mode.")
            return False
        self._language_listener = on_language_change

        if self._local_stt is None:
            threading.Thread(
                target=self._preload_local_stt,
                name="aastra-local-stt-preload",
                daemon=True,
            ).start()

        import websockets

        lang = self.language or "en"
        in_rate = config.CLOUD_LIVE_IN_RATE
        out_rate = config.CLOUD_LIVE_OUT_RATE
        hw_in_rate = _resolve_stream_samplerate(
            in_rate,
            is_input=True,
            device=self.mic_id,
            channels=1,
            dtype="int16",
        )
        if hw_in_rate != in_rate:
            print(f"[live] Mic input resampling {hw_in_rate}Hz -> {in_rate}Hz.")
        chunk_frames = int(hw_in_rate * config.CLOUD_LIVE_CHUNK_MS / 1000)
        trim_chunks = max(0, int(round(config.TRIM_START_SECONDS * 1000 / config.CLOUD_LIVE_CHUNK_MS)))
        pre_roll_chunks = max(1, int(round(config.PRE_ROLL_SECONDS * 1000 / config.CLOUD_LIVE_CHUNK_MS)))
        silence_chunks_end = max(3, int(round(config.CLOUD_LIVE_SILENCE_SEC * 1000 / config.CLOUD_LIVE_CHUNK_MS)))
        min_active_chunks = max(2, int(round(config.MIN_SPEECH_SECONDS * 1000 / config.CLOUD_LIVE_CHUNK_MS)))

        player = PcmPlayer(sample_rate=out_rate)
        self._active_player = player
        loop = asyncio.get_running_loop()
        self._active_live_loop = loop
        mic_q: asyncio.Queue[bytes] = asyncio.Queue(maxsize=120)

        def drain_mic_queue() -> None:
            while not mic_q.empty():
                try:
                    mic_q.get_nowait()
                except asyncio.QueueEmpty:
                    break

        def mic_callback(indata, frames, time_info, status):
            if stop_event and stop_event.is_set():
                return
            try:
                loop.call_soon_threadsafe(mic_q.put_nowait, bytes(indata))
            except (asyncio.QueueFull, RuntimeError):
                pass

        def emit_status(msg: str) -> None:
            if stop_event and stop_event.is_set():
                return
            if on_status:
                on_status(msg)
            else:
                print(f"  [{msg}]", flush=True)

        reconnects = 0
        fatal_error = False
        bg_tasks: set[asyncio.Task[Any]] = set()

        try:
            with sd.RawInputStream(
                samplerate=hw_in_rate,
                channels=1,
                dtype="int16",
                blocksize=chunk_frames,
                device=self.mic_id,
                callback=mic_callback,
            ):
                while not (stop_event and stop_event.is_set()):
                    drain_mic_queue()

                    session_lang = self.language or lang
                    settings = deepgram_client.build_settings(
                        lang=session_lang,
                        prompt=self._live_system_prompt(session_lang),
                        functions=(
                            tools.to_deepgram_functions(config.DEEPGRAM_FUNCTIONS_DEFER_UNTIL_EOT)
                            if tools is not None
                            else []
                        ),
                    )

                    state: dict[str, Any] = {
                        "busy": False,
                        "turn_end_sent_at": 0.0,
                        "last_activity_at": 0.0,
                        "first_audio_sec": 0.0,
                        "first_audio_logged": False,
                        "in_text": [],
                        "out_text": [],
                        "skip_user_echo": False,
                        "piper_stop": None,
                        "piper_task": None,
                    }
                    should_reconnect = False

                    try:
                        emit_status("Connecting to Deepgram Voice Agent...")
                        ws = await deepgram_client.connect_agent(settings)
                        self._active_live_ws = ws

                        try:
                            if self._df_stream is not None:
                                try:
                                    self._df_stream.reset()
                                except Exception:
                                    pass

                            pending_ack = self._pending_lang_ack
                            self._pending_lang_ack = None
                            pending_wake = self._consume_pending_wake_text()
                            if pending_ack is not None:
                                ack_lang, heard_text = pending_ack
                                now_t = time.perf_counter()
                                state["busy"] = True
                                state["first_audio_logged"] = False
                                state["first_audio_sec"] = 0.0
                                state["turn_end_sent_at"] = now_t
                                state["last_activity_at"] = now_t
                                state["in_text"] = [heard_text]
                                state["out_text"] = []
                                state["skip_user_echo"] = True
                                ack_prompt = (
                                    "Reply very briefly in Nepali confirming you will now speak Nepali."
                                    if ack_lang == "ne"
                                    else "Reply very briefly in English confirming you will now speak English."
                                )
                                emit_status("Thinking / replying...")
                                await ws.send(
                                    json.dumps({"type": "InjectUserMessage", "content": ack_prompt})
                                )
                            elif pending_wake is not None:
                                self.wake()
                                now_t = time.perf_counter()
                                state["busy"] = True
                                state["first_audio_logged"] = False
                                state["first_audio_sec"] = 0.0
                                state["turn_end_sent_at"] = now_t
                                state["last_activity_at"] = now_t
                                state["in_text"] = [pending_wake] if pending_wake else []
                                state["out_text"] = []
                                state["skip_user_echo"] = True
                                wake_prompt = pending_wake or (
                                    "Reply very briefly in Nepali saying you are listening and ready."
                                    if (self.language or session_lang) == "ne"
                                    else "Reply very briefly in one short sentence saying you are listening and ready."
                                )
                                emit_status("Thinking / replying...")
                                await ws.send(
                                    json.dumps({"type": "InjectUserMessage", "content": wake_prompt})
                                )
                            else:
                                emit_status(
                                    "Listening..."
                                    if self.is_awake
                                    else "Waiting for 'Hey Astra'..."
                                )

                            async def sender() -> None:
                                skipped = 0
                                speaking = False
                                active_chunks = 0
                                silent_chunks = 0
                                wake_pre_roll: deque[np.ndarray] = deque(maxlen=pre_roll_chunks)
                                wake_buffer: list[np.ndarray] = []
                                wake_max_chunks = max(
                                    10, int(round(6000 / config.CLOUD_LIVE_CHUNK_MS))
                                )
                                last_awake_state = self.is_awake
                                last_keepalive_at = time.monotonic()

                                while not (stop_event and stop_event.is_set()):
                                    cur_awake = self.is_awake
                                    if cur_awake != last_awake_state:
                                        last_awake_state = cur_awake
                                        speaking = False
                                        active_chunks = 0
                                        silent_chunks = 0
                                        wake_pre_roll.clear()
                                        wake_buffer.clear()
                                        last_keepalive_at = time.monotonic()
                                        if not state["busy"]:
                                            emit_status(
                                                "Listening..."
                                                if cur_awake
                                                else "Waiting for 'Hey Astra'..."
                                            )

                                    if (
                                        self.require_wake_word
                                        and not cur_awake
                                        and time.monotonic() - last_keepalive_at
                                        >= config.DEEPGRAM_KEEPALIVE_SEC
                                    ):
                                        await ws.send(json.dumps({"type": "KeepAlive"}))
                                        last_keepalive_at = time.monotonic()

                                    try:
                                        raw = await asyncio.wait_for(mic_q.get(), timeout=0.4)
                                    except asyncio.TimeoutError:
                                        if (
                                            state["busy"]
                                            and state["last_activity_at"]
                                            and (
                                                time.perf_counter() - state["last_activity_at"]
                                                > config.CLOUD_LIVE_REPLY_TIMEOUT_SEC
                                            )
                                        ):
                                            state["busy"] = False
                                            state["turn_end_sent_at"] = 0.0
                                            state["last_activity_at"] = 0.0
                                            emit_status(
                                                "Listening..."
                                                if self.is_awake
                                                else "Waiting for 'Hey Astra'..."
                                            )
                                        continue

                                    if stop_event and stop_event.is_set():
                                        break

                                    if skipped < trim_chunks:
                                        skipped += 1
                                        continue

                                    raw_f32 = np.frombuffer(raw, dtype="<i2").astype(np.float32) / 32768.0
                                    if hw_in_rate != in_rate:
                                        raw_f32 = _resample_f32(raw_f32, hw_in_rate, in_rate)
                                        raw = _float32_to_pcm16_bytes(raw_f32)
                                    rms = float(np.sqrt(np.mean(raw_f32 * raw_f32)))

                                    # Wake-word standby: buffer locally and never stream audio to the
                                    # agent until "Hey Astra" / "Aastra" is detected.
                                    if self.require_wake_word and not cur_awake:
                                        if not speaking:
                                            wake_pre_roll.append(raw_f32)
                                            if rms >= self.start_threshold:
                                                speaking = True
                                                active_chunks = 1
                                                silent_chunks = 0
                                                wake_buffer = list(wake_pre_roll)
                                                wake_pre_roll.clear()
                                        else:
                                            wake_buffer.append(raw_f32)
                                            if rms >= self.continue_threshold:
                                                active_chunks += 1
                                                silent_chunks = 0
                                            else:
                                                silent_chunks += 1

                                            if (
                                                silent_chunks >= silence_chunks_end
                                                or len(wake_buffer) >= wake_max_chunks
                                            ):
                                                speaking = False
                                                silent_chunks = 0
                                                chunks = wake_buffer
                                                wake_buffer = []
                                                if active_chunks < min_active_chunks:
                                                    active_chunks = 0
                                                    continue
                                                active_chunks = 0

                                                clip = np.concatenate(chunks).astype(np.float32)
                                                try:
                                                    detected, command, heard = await asyncio.to_thread(
                                                        self.detect_wake_from_audio, clip
                                                    )
                                                except Exception as exc:
                                                    print(f"[live] Wake STT check failed: {exc}")
                                                    continue

                                                if stop_event and stop_event.is_set():
                                                    break

                                                if not detected:
                                                    continue

                                                if is_sleep_command(command):
                                                    self.sleep()
                                                    emit_status("Waiting for 'Hey Astra'...")
                                                    continue

                                                self.wake()
                                                last_awake_state = True
                                                drain_mic_queue()
                                                emit_status("Wake word detected")

                                                if stop_event and stop_event.is_set():
                                                    break

                                                now_t = time.perf_counter()
                                                state["busy"] = True
                                                state["first_audio_logged"] = False
                                                state["first_audio_sec"] = 0.0
                                                state["turn_end_sent_at"] = now_t
                                                state["last_activity_at"] = now_t
                                                state["in_text"] = [command or heard]
                                                state["out_text"] = []
                                                state["skip_user_echo"] = True
                                                emit_status("Thinking / replying...")
                                                prompt = (
                                                    command
                                                    if command
                                                    else (
                                                        "Reply very briefly in Nepali saying you are listening and ready."
                                                        if (self.language or session_lang) == "ne"
                                                        else "Reply very briefly in one short sentence saying you are listening and ready."
                                                    )
                                                )
                                                await ws.send(
                                                    json.dumps(
                                                        {"type": "InjectUserMessage", "content": prompt}
                                                    )
                                                )
                                        continue

                                    if not self.using_nvidia_broadcast and self._df_stream is not None:
                                        clean_f32 = await asyncio.to_thread(self._denoise_live_chunk, raw_f32)
                                        if clean_f32.size == 0:
                                            continue
                                        send_bytes = _float32_to_pcm16_bytes(clean_f32)
                                    else:
                                        send_bytes = raw

                                    if stop_event and stop_event.is_set():
                                        break
                                    await ws.send(send_bytes)
                                    if rms >= self.start_threshold:
                                        self._refresh_wake_window()

                            async def receiver() -> bool:
                                nonlocal reconnects, fatal_error
                                while not (stop_event and stop_event.is_set()):
                                    try:
                                        raw_msg = await ws.recv()
                                    except websockets.ConnectionClosed as exc:
                                        if stop_event and stop_event.is_set():
                                            player.abort()
                                            return False
                                        print(f"[live] Connection closed ({exc}); reconnecting...")
                                        return True

                                    if stop_event and stop_event.is_set():
                                        player.abort()
                                        return False

                                    use_piper_ne = session_lang == "ne" and config.PIPER_NE_MODEL.exists()
                                    if isinstance(raw_msg, bytes):
                                        if use_piper_ne or not raw_msg:
                                            continue
                                        if not state["first_audio_logged"]:
                                            base_t = state["turn_end_sent_at"] or time.perf_counter()
                                            elapsed = round(time.perf_counter() - base_t, 2)
                                            state["first_audio_sec"] = elapsed
                                            state["first_audio_logged"] = True
                                            self.last_stats["tts_ttfa_sec"] = elapsed
                                            self.last_stats["engine"] = f"cloud/{config.CLOUD_LIVE_LABEL}"
                                            emit_status(f"Speaking (first audio {elapsed:.2f}s)...")
                                        state["last_activity_at"] = time.perf_counter()
                                        player.push(raw_msg)
                                        continue

                                    try:
                                        msg = json.loads(raw_msg)
                                    except json.JSONDecodeError:
                                        continue
                                    mtype = msg.get("type")

                                    if mtype == "ConversationText":
                                        role = msg.get("role")
                                        content = str(msg.get("content") or "").strip()
                                        if not content:
                                            continue
                                        if role == "user":
                                            if state["skip_user_echo"]:
                                                state["skip_user_echo"] = False
                                                state["last_activity_at"] = time.perf_counter()
                                                continue
                                            if config.ENABLE_VOICE_LANG_SWITCH:
                                                switch_target = detect_language_switch_command(content)
                                                if switch_target and switch_target != session_lang:
                                                    self.language = switch_target
                                                    self._pending_lang_ack = (switch_target, content)
                                                    print(
                                                        "[voice] Language switched by voice command to: "
                                                        f"{LANGUAGE_LABELS[switch_target]} ({switch_target})"
                                                    )
                                                    listener = self._language_listener
                                                    if listener is not None:
                                                        try:
                                                            listener(switch_target)
                                                        except Exception as cb_exc:
                                                            print(f"[voice] Language listener error: {cb_exc}")
                                                    return True
                                            state["in_text"].append(content)
                                            if not state["busy"]:
                                                state["busy"] = True
                                                state["first_audio_logged"] = False
                                                state["first_audio_sec"] = 0.0
                                                state["out_text"].clear()
                                                state["turn_end_sent_at"] = time.perf_counter()
                                            state["last_activity_at"] = time.perf_counter()
                                        elif role == "assistant":
                                            state["out_text"].append(content)
                                            state["last_activity_at"] = time.perf_counter()
                                            if use_piper_ne:
                                                # Deepgram has no Nepali TTS voice: speak the reply with local Piper.
                                                piper_stop = threading.Event()
                                                state["piper_stop"] = piper_stop
                                                self._active_piper_stop = piper_stop
                                                if not state["first_audio_logged"]:
                                                    base_t = state["turn_end_sent_at"] or time.perf_counter()
                                                    elapsed = round(time.perf_counter() - base_t, 2)
                                                    state["first_audio_sec"] = elapsed
                                                    state["first_audio_logged"] = True
                                                    self.last_stats["tts_ttfa_sec"] = elapsed
                                                    self.last_stats["engine"] = f"cloud/{config.CLOUD_LIVE_LABEL}"
                                                    emit_status(f"Speaking (first audio {elapsed:.2f}s)...")
                                                state["piper_task"] = asyncio.create_task(
                                                    asyncio.to_thread(self.speak_local, content, "ne", piper_stop)
                                                )
                                    elif mtype == "UserStartedSpeaking":
                                        player.clear()
                                        piper_stop = state.get("piper_stop")
                                        if piper_stop is not None:
                                            piper_stop.set()
                                        state["out_text"].clear()
                                        state["first_audio_logged"] = False
                                        state["first_audio_sec"] = 0.0
                                    elif mtype == "FunctionCallRequest":
                                        responses: list[dict[str, Any]] = []
                                        for fn in msg.get("functions") or []:
                                            if not fn.get("client_side"):
                                                continue
                                            if stop_event and stop_event.is_set():
                                                player.abort()
                                                return False
                                            fc_name = str(fn.get("name") or "")
                                            fc_id = fn.get("id")
                                            fc_args = deepgram_client.parse_arguments(fn.get("arguments"))
                                            emit_status(f"Running tool: {fc_name}...")
                                            if tools is not None:
                                                result = await asyncio.to_thread(tools.execute, fc_name, fc_args)
                                            else:
                                                result = {"ok": False, "error": f"Unknown tool: {fc_name}"}
                                            if stop_event and stop_event.is_set():
                                                player.abort()
                                                return False
                                            if on_tool_call:
                                                try:
                                                    on_tool_call(fc_name, fc_args, result)
                                                except Exception as cb_exc:
                                                    print(f"[live] on_tool_call error: {cb_exc}")
                                            payload: dict[str, Any] = {
                                                "type": "FunctionCallResponse",
                                                "id": fc_id,
                                                "name": fc_name,
                                                "content": json.dumps(result, ensure_ascii=False),
                                            }
                                            if fn.get("thought_signature"):
                                                payload["thought_signature"] = fn["thought_signature"]
                                            responses.append(payload)
                                        if responses:
                                            state["turn_end_sent_at"] = state["turn_end_sent_at"] or time.perf_counter()
                                            state["last_activity_at"] = time.perf_counter()
                                            for payload in responses:
                                                await ws.send(json.dumps(payload))
                                            emit_status("Thinking / replying...")
                                    elif mtype == "AgentAudioDone":
                                        heard = " ".join(state["in_text"]).strip()
                                        replied = " ".join(state["out_text"]).strip()
                                        ttfa = float(state["first_audio_sec"])
                                        piper_task = state.get("piper_task")
                                        state_ref = state
                                        state_ref["in_text"] = []
                                        state_ref["out_text"] = []
                                        state_ref["first_audio_logged"] = False
                                        state_ref["first_audio_sec"] = 0.0
                                        state_ref["piper_task"] = None
                                        state_ref["piper_stop"] = None
                                        reconnects = 0

                                        async def finish_turn(
                                            heard: str = heard,
                                            replied: str = replied,
                                            ttfa: float = ttfa,
                                            piper_task: Any = piper_task,
                                            state_ref: dict[str, Any] = state_ref,
                                        ) -> None:
                                            try:
                                                if session_lang == "ne" and piper_task is not None:
                                                    await asyncio.gather(piper_task, return_exceptions=True)
                                                else:
                                                    await asyncio.to_thread(player.wait_drained, stop_event)
                                            except Exception as fin_exc:
                                                print(f"[live] Turn finish error: {fin_exc}")
                                            if stop_event and stop_event.is_set():
                                                return
                                            if heard and self.require_wake_word and is_sleep_command(heard):
                                                self.sleep()
                                            if on_turn:
                                                on_turn(self.language or session_lang, heard, replied, ttfa)
                                            else:
                                                cur = self.language or session_lang
                                                if heard:
                                                    print(f"You   [{cur}]: {heard}")
                                                if replied:
                                                    print(f"AASTRA[{cur}] (first audio {ttfa:.2f}s): {replied}\n")
                                            state_ref["busy"] = False
                                            state_ref["turn_end_sent_at"] = 0.0
                                            state_ref["last_activity_at"] = 0.0
                                            if self.is_awake:
                                                self._refresh_wake_window()
                                                emit_status("Listening...")
                                            else:
                                                emit_status("Waiting for 'Hey Astra'...")

                                        task = asyncio.create_task(finish_turn())
                                        bg_tasks.add(task)
                                        task.add_done_callback(bg_tasks.discard)
                                    elif mtype == "Error":
                                        code = msg.get("code") or ""
                                        desc = msg.get("description") or ""
                                        print(f"[live] Deepgram error {code}: {desc}")
                                        if code in _DEEPGRAM_TRANSIENT_ERRORS:
                                            return not (stop_event and stop_event.is_set())
                                        fatal_error = True
                                        return False
                                    elif mtype == "Warning":
                                        print(
                                            f"[live] Deepgram warning {msg.get('code')}: {msg.get('description')}"
                                        )
                                return False

                            send_task = asyncio.create_task(sender())
                            recv_task = asyncio.create_task(receiver())
                            try:
                                done, pending = await asyncio.wait(
                                    {send_task, recv_task},
                                    return_when=asyncio.FIRST_COMPLETED,
                                )
                                for task in pending:
                                    task.cancel()
                                await asyncio.gather(*pending, return_exceptions=True)

                                if stop_event and stop_event.is_set():
                                    should_reconnect = False
                                elif recv_task in done and not recv_task.cancelled():
                                    if recv_task.exception() is not None:
                                        raise recv_task.exception()
                                    should_reconnect = bool(recv_task.result())
                                elif send_task in done and not send_task.cancelled():
                                    if send_task.exception() is not None:
                                        raise send_task.exception()
                                    should_reconnect = not (stop_event and stop_event.is_set())
                                else:
                                    should_reconnect = False
                            finally:
                                self._active_live_ws = None
                                piper_task = state.get("piper_task")
                                if piper_task is not None:
                                    piper_task.cancel()
                                piper_stop = state.get("piper_stop")
                                if piper_stop is not None:
                                    piper_stop.set()
                                self._active_piper_stop = None
                                try:
                                    await ws.close()
                                except Exception:
                                    pass
                        except asyncio.CancelledError:
                            raise
                        except Exception:
                            self._active_live_ws = None
                            raise
                    except asyncio.CancelledError:
                        raise
                    except Exception as exc:
                        self._active_live_ws = None
                        if stop_event and stop_event.is_set():
                            break
                        reconnects += 1
                        print(
                            f"[live] Connection error ({reconnects}/{config.CLOUD_LIVE_MAX_RECONNECTS}): {exc}"
                        )
                        if reconnects >= config.CLOUD_LIVE_MAX_RECONNECTS:
                            return False
                        await asyncio.sleep(min(2.0 * reconnects, 4.0))
                        should_reconnect = True

                    if not should_reconnect:
                        break
                    await asyncio.sleep(0.2)
            return not fatal_error
        finally:
            for task in list(bg_tasks):
                task.cancel()
            self._active_live_ws = None
            self._active_live_loop = None
            self._active_piper_stop = None
            self._language_listener = None
            if self._active_player is player:
                self._active_player = None
            player.close()

    def run_live(
        self,
        on_status: Callable[[str], None] | None = None,
        on_turn: Callable[[str, str, str, float], None] | None = None,
        on_tool_call: Callable[[str, dict[str, Any], dict[str, Any]], None] | None = None,
        on_language_change: Callable[[str], None] | None = None,
        tools: Any = None,
        stop_event: threading.Event | None = None,
    ) -> bool:
        """Blocking wrapper for Deepgram Voice Agent. Returns False if Cloud fails."""
        return asyncio.run(
            self._run_live_async(
                on_status=on_status,
                on_turn=on_turn,
                on_tool_call=on_tool_call,
                on_language_change=on_language_change,
                tools=tools,
                stop_event=stop_event,
            )
        )

    # -------------------------------------------------------------------------
    # Single-Shot STT (Cloud: Deepgram Nova-3 REST | Local: DontHash/neptrans-v4-ct2)
    # -------------------------------------------------------------------------
    def transcribe_cloud(
        self,
        audio: np.ndarray,
        language: str | None | object = _UNSET,
    ) -> tuple[str, str]:
        if audio.size == 0:
            return "", self.language or "en"

        active_lang: str | None = self.language if language is _UNSET else language  # type: ignore[assignment]
        t0 = time.perf_counter()
        wav_bytes = _encode_wav_bytes(audio, self.sample_rate)
        lang_code = (
            config.DEEPGRAM_STT_LANG_NE if active_lang == "ne" else config.DEEPGRAM_STT_LANG_EN
        )
        text = deepgram_client.transcribe_wav(wav_bytes, lang_code)

        self.last_stats["stt_sec"] = round(time.perf_counter() - t0, 2)
        self.last_stats["stt_engine"] = f"cloud/deepgram/{config.DEEPGRAM_STT_MODEL}"

        resolved_lang = active_lang if active_lang in self.supported_languages else detect_text_language(text)
        return text, resolved_lang

    def _load_local_stt(self, device: str, compute: str | None = None) -> WhisperModel:
        if compute is None:
            compute = (
                config.LOCAL_STT_COMPUTE_GPU if device == "cuda" else config.LOCAL_STT_COMPUTE_CPU
            )
        print(f"[voice] Loading local STT ({config.LOCAL_STT_MODEL}) on {device}/{compute}...")
        model = WhisperModel(
            config.LOCAL_STT_MODEL,
            revision=config.LOCAL_STT_REVISION,
            device=device,
            compute_type=compute,
        )
        self.whisper_device = device
        self.whisper_compute = compute
        return model

    def _get_local_stt(self) -> WhisperModel:
        if self._local_stt is not None:
            return self._local_stt
        with self._local_stt_lock:
            if self._local_stt is not None:
                return self._local_stt
            try:
                self._local_stt = self._load_local_stt(
                    config.LOCAL_STT_DEVICE, config.LOCAL_STT_COMPUTE_GPU
                )
            except Exception as exc:
                print(f"[voice] {config.LOCAL_STT_DEVICE} load failed ({exc}); falling back to CPU int8.")
                self._local_stt = self._load_local_stt("cpu", config.LOCAL_STT_COMPUTE_CPU)
        return self._local_stt

    def _preload_local_stt(self) -> None:
        time.sleep(2.0)
        try:
            self._get_local_stt()
        except Exception as exc:
            print(f"[voice] Local STT preload skipped ({exc}).")

    def preload_wake_stt(self) -> None:
        """Warm up the local STT model used for bilingual wake-word standby checks."""
        if self._local_stt is not None:
            return
        try:
            self._get_local_stt()
        except Exception as exc:
            print(f"[voice] Wake STT preload skipped ({exc}).")

    def transcribe_local(
        self,
        audio: np.ndarray,
        language: str | None | object = _UNSET,
    ) -> tuple[str, str]:
        if audio.size == 0:
            return "", self.language or "en"

        active_lang: str | None = self.language if language is _UNSET else language  # type: ignore[assignment]
        stt = self._get_local_stt()
        t0 = time.perf_counter()
        try:
            segments, info = stt.transcribe(
                audio,
                language=active_lang,
                task="transcribe",
                beam_size=config.LOCAL_STT_BEAM_SIZE,
                vad_filter=True,
                vad_parameters=dict(
                    min_silence_duration_ms=config.VAD_MIN_SILENCE_MS,
                    speech_pad_ms=config.VAD_SPEECH_PAD_MS,
                ),
                condition_on_previous_text=False,
            )
            text = " ".join(seg.text.strip() for seg in segments).strip()
        except Exception as exc:
            if self.whisper_device != "cpu":
                print(f"[voice] CUDA transcribe failed ({exc}); switching local STT to CPU int8.")
                self._local_stt = self._load_local_stt("cpu", config.LOCAL_STT_COMPUTE_CPU)
                return self.transcribe_local(audio, language=active_lang)
            raise

        self.last_stats["stt_sec"] = round(time.perf_counter() - t0, 2)
        self.last_stats["stt_engine"] = f"local/{self.whisper_device}/{self.whisper_compute}"

        if active_lang in self.supported_languages:
            return text, active_lang

        probs = dict(info.all_language_probs or [])
        en_score = probs.get("en", 0.0)
        ne_score = sum(probs.get(code, 0.0) for code in _DEVANAGARI_LANG_GROUP)
        detected = "ne" if (_DEVANAGARI_RE.search(text) or ne_score >= en_score) else "en"
        return text, detected

    def transcribe(
        self,
        audio: np.ndarray,
        language: str | None | object = _UNSET,
    ) -> tuple[str, str]:
        active_lang: str | None = self.language if language is _UNSET else language  # type: ignore[assignment]
        if audio.size == 0:
            return "", active_lang or "en"

        if self.mode == "cloud":
            try:
                return self.transcribe_cloud(audio, language=active_lang)
            except Exception as exc:
                if config.AUTO_FALLBACK_TO_LOCAL:
                    print(f"[voice] Cloud STT failed ({exc}); falling back to Local STT.")
                    return self.transcribe_local(audio, language=active_lang)
                raise

        return self.transcribe_local(audio, language=active_lang)

    transcribe_with_language = transcribe

    def detect_wake_from_audio(self, audio: np.ndarray) -> tuple[bool, str, str]:
        """Transcribe a standby clip in English and Nepali, then test for the wake phrase.

        Returns ``(detected, command_text, heard_text)``. Short wake-word clips are too
        short for Whisper's language auto-detect, so we run explicit passes in both
        languages (locked language first) and stop as soon as the wake phrase matches.
        """
        if audio.size == 0:
            return False, "", ""
        primary = self.language if self.language in self.supported_languages else "en"
        order = (primary, "ne" if primary == "en" else "en")
        results: list[str] = []
        local_error: Exception | None = None

        for lang in order:
            try:
                heard, _ = self.transcribe_local(audio, language=lang)
            except Exception as exc:
                local_error = exc
                break
            detected, command = detect_wake_word(heard)
            if detected:
                return True, command, heard
            results.append(heard)

        if local_error is not None:
            print(f"[voice] Local wake STT failed ({local_error}); trying Cloud STT.")
            last_exc: Exception | None = None
            for lang in order:
                try:
                    heard, _ = self.transcribe_cloud(audio, language=lang)
                except Exception as exc:
                    last_exc = exc
                    continue
                detected, command = detect_wake_word(heard)
                if detected:
                    return True, command, heard
                results.append(heard)
            if not results and last_exc is not None:
                raise last_exc

        return False, "", results[0] if results else ""

    def listen(
        self,
        on_status: Callable[[str], None] | None = None,
        stop_event: threading.Event | None = None,
    ) -> tuple[str, str]:
        audio = self.record_until_silence(on_status=on_status, stop_event=stop_event)
        if audio.size == 0:
            return "", self.language or "en"
        if on_status:
            on_status("Processing...")
        return self.transcribe(audio)

    # -------------------------------------------------------------------------
    # Single-Shot TTS (Cloud: Deepgram Flux TTS REST | Local: Piper)
    # -------------------------------------------------------------------------
    def speak_cloud(
        self,
        text: str,
        lang: str | None = None,
        stop_event: threading.Event | None = None,
    ) -> None:
        text = (text or "").strip()
        if not text or (stop_event and stop_event.is_set()):
            return

        target_lang = lang or self.language or detect_text_language(text)
        model = (
            config.DEEPGRAM_TTS_MODEL_NE
            if target_lang == "ne"
            else config.DEEPGRAM_TTS_MODEL_EN
        )

        t0 = time.perf_counter()
        pcm = deepgram_client.speak_pcm(text, model)
        if stop_event and stop_event.is_set():
            return
        if not pcm:
            raise RuntimeError("No audio data returned by TTS.")

        audio, sample_rate = _decode_audio_bytes(pcm, default_rate=config.CLOUD_LIVE_OUT_RATE)
        self.last_stats["tts_sec"] = round(time.perf_counter() - t0, 2)
        self.last_stats["tts_engine"] = f"cloud/deepgram/{model}"
        if audio.size > 0 and not (stop_event and stop_event.is_set()):
            _play_audio_interruptible(audio, sample_rate, stop_event=stop_event)

    def _get_piper_voice(self, lang: str) -> PiperVoice:
        lang = "ne" if lang == "ne" else "en"
        if lang in self._piper_voices:
            return self._piper_voices[lang]

        model_path: Path = config.PIPER_NE_MODEL if lang == "ne" else config.PIPER_EN_MODEL
        if not model_path.exists():
            raise FileNotFoundError(
                f"Piper voice model for '{lang}' not found at: {model_path}\n"
                f"Expected inside: {config.VOICES_DIR}"
            )
        voice = PiperVoice.load(str(model_path))
        self._piper_voices[lang] = voice
        return voice

    def speak_local(
        self,
        text: str,
        lang: str | None = None,
        stop_event: threading.Event | None = None,
    ) -> None:
        text = (text or "").strip()
        if not text or (stop_event and stop_event.is_set()):
            return

        t0 = time.perf_counter()
        lang = lang or self.language or detect_text_language(text)
        voice = self._get_piper_voice(lang)
        sample_rate = getattr(getattr(voice, "config", None), "sample_rate", 22050)

        if hasattr(voice, "synthesize_stream_raw"):
            pcm = b"".join(voice.synthesize_stream_raw(text))
            audio = np.frombuffer(pcm, dtype=np.int16).astype(np.float32) / 32768.0
        else:
            chunks = []
            for chunk in voice.synthesize(text):
                if stop_event and stop_event.is_set():
                    return
                if hasattr(chunk, "sample_rate") and chunk.sample_rate:
                    sample_rate = chunk.sample_rate
                if hasattr(chunk, "audio_float_array"):
                    chunks.append(np.asarray(chunk.audio_float_array, dtype=np.float32))
                elif hasattr(chunk, "audio_int16_bytes"):
                    arr = np.frombuffer(chunk.audio_int16_bytes, dtype=np.int16).astype(np.float32) / 32768.0
                    chunks.append(arr)
            if not chunks:
                return
            audio = np.concatenate(chunks)

        if stop_event and stop_event.is_set():
            return
        self.last_stats["tts_sec"] = round(time.perf_counter() - t0, 2)
        self.last_stats["tts_engine"] = f"local/piper-{lang}"
        if audio.size > 0:
            _play_audio_interruptible(audio, sample_rate, stop_event=stop_event)

    def speak(
        self,
        text: str,
        lang: str | None = None,
        on_status: Callable[[str], None] | None = None,
        stop_event: threading.Event | None = None,
    ) -> None:
        if not (text or "").strip() or (stop_event and stop_event.is_set()):
            return

        target_lang = lang or self.language or detect_text_language(text)
        if on_status:
            on_status("Speaking...")

        if self.mode == "cloud":
            if target_lang == "ne" and config.PIPER_NE_MODEL.exists():
                self.speak_local(text, lang=target_lang, stop_event=stop_event)
                return
            try:
                self.speak_cloud(text, lang=target_lang, stop_event=stop_event)
                return
            except Exception as exc:
                if stop_event and stop_event.is_set():
                    return
                if config.AUTO_FALLBACK_TO_LOCAL:
                    print(f"[voice] Cloud TTS failed ({exc}); falling back to Local Piper.")
                    self.speak_local(text, lang=target_lang, stop_event=stop_event)
                    return
                raise

        self.speak_local(text, lang=target_lang, stop_event=stop_event)

    # -------------------------------------------------------------------------
    # Local Backup Loop (DontHash/neptrans-v4-ct2 + Ollama qwen3:4b + Piper TTS)
    # -------------------------------------------------------------------------
    def run_local_loop(
        self,
        brain: Any = None,
        on_status: Callable[[str], None] | None = None,
        on_turn: Callable[[str, str, str, float], None] | None = None,
        on_tool_call: Callable[[str, dict[str, Any], dict[str, Any]], None] | None = None,
        on_language_change: Callable[[str], None] | None = None,
        stop_event: threading.Event | None = None,
    ) -> None:
        self._language_listener = on_language_change
        lang_label = LANGUAGE_LABELS.get(self.language or "en", "English")
        brain_label = config.OLLAMA_MODEL if brain is not None else "echo"
        print(
            f"\n--- AASTRA LOCAL Backup | Brain: {brain_label} | Language: {lang_label} "
            f"({self.language or 'en'}) | Pause cutoff: {config.SILENCE_DURATION_SEC}s "
            f"| Wake word: {self.require_wake_word} ---\n"
        )
        while not (stop_event and stop_event.is_set()):
            self.last_stats.clear()

            def _status_for_listen(msg: str) -> None:
                if stop_event and stop_event.is_set():
                    return
                if on_status:
                    if msg == "Listening..." and self.require_wake_word and not self.is_awake:
                        on_status("Waiting for 'Hey Astra'...")
                    else:
                        on_status(msg)

            pending_wake = self._consume_pending_wake_text()
            if pending_wake is not None:
                self.wake()
                lang = self.language or detect_text_language(pending_wake)
                if not pending_wake:
                    ack = "हजुर, भन्नुहोस्।" if lang == "ne" else "Yes, I'm listening."
                    if on_status and not (stop_event and stop_event.is_set()):
                        on_status("Speaking...")
                    if not (stop_event and stop_event.is_set()):
                        self.speak_local(ack, lang=lang, stop_event=stop_event)
                    if stop_event and stop_event.is_set():
                        break
                    if on_turn:
                        on_turn(lang, "", ack, 0.0)
                    continue
                text = pending_wake
                if on_status and not (stop_event and stop_event.is_set()):
                    on_status("Listening...")
            elif self.require_wake_word and not self.is_awake:
                audio = self.record_until_silence(
                    on_status=_status_for_listen,
                    stop_event=stop_event,
                )
                if stop_event and stop_event.is_set():
                    break
                if audio.size == 0:
                    continue
                if on_status and not (stop_event and stop_event.is_set()):
                    on_status("Processing...")
                detected, _command, heard = self.detect_wake_from_audio(audio)
                if stop_event and stop_event.is_set():
                    break
                if not detected:
                    continue
                text, lang = heard, detect_text_language(heard)
            else:
                text, lang = self.listen(on_status=_status_for_listen, stop_event=stop_event)
                if stop_event and stop_event.is_set():
                    break
                if not text:
                    continue

            # Strict wake-word gating: when asleep, ignore everything unless "Hey Astra"/"Aastra" is heard
            if self.require_wake_word and not self.is_awake:
                detected, command = detect_wake_word(text)
                if not detected:
                    continue
                self.wake()
                if on_status and not (stop_event and stop_event.is_set()):
                    on_status("Wake word detected")
                if not command:
                    ack = "हजुर, भन्नुहोस्।" if lang == "ne" else "Yes, I'm listening."
                    if stop_event and stop_event.is_set():
                        break
                    self.speak_local(ack, lang=lang, stop_event=stop_event)
                    if stop_event and stop_event.is_set():
                        break
                    if on_turn:
                        on_turn(lang, text, ack, 0.0)
                    continue
                text = command
            else:
                # If user repeats wake word while already awake, strip it cleanly
                detected, command = detect_wake_word(text)
                if detected and command:
                    text = command
                if self.require_wake_word and is_sleep_command(text):
                    self.sleep()
                    if on_status and not (stop_event and stop_event.is_set()):
                        on_status("Waiting for 'Hey Astra'...")
                    continue
                self._refresh_wake_window()

            if stop_event and stop_event.is_set():
                break

            switch_target = self.check_language_switch(text)
            if switch_target:
                ack = (
                    "अब म नेपालीमा बोल्छु।"
                    if switch_target == "ne"
                    else "Okay, I will speak English from now on."
                )
                if on_status and not (stop_event and stop_event.is_set()):
                    on_status("Speaking...")
                if not (stop_event and stop_event.is_set()):
                    self.speak_local(ack, lang=switch_target, stop_event=stop_event)
                if stop_event and stop_event.is_set():
                    break
                if on_turn:
                    on_turn(switch_target, text, ack, 0.0)
                continue
            rec_s = self.last_stats.get("audio_sec", 0.0)
            stt_s = self.last_stats.get("stt_sec", 0.0)
            stt_eng = self.last_stats.get("stt_engine", "?")

            reply_text = text
            brain_s = 0.0
            if brain is not None:
                if on_status and not (stop_event and stop_event.is_set()):
                    on_status(f"Thinking ({config.OLLAMA_MODEL})...")
                t_b = time.perf_counter()
                try:
                    reply_text, _ = brain.reply_local(
                        text,
                        lang=lang,
                        on_tool_call=on_tool_call,
                    )
                    brain_s = round(time.perf_counter() - t_b, 2)
                except Exception as exc:
                    print(f"[voice] Local brain error: {exc}")
                    reply_text = (
                        "ओलामा चालु छैन जस्तो छ।"
                        if lang == "ne"
                        else "Local brain is unavailable. Please make sure Ollama is running."
                    )

            # Never speak or emit a reply if the mic was closed while thinking
            if stop_event and stop_event.is_set():
                break
            if not reply_text:
                continue

            if on_status:
                on_status("Speaking...")
            self.speak_local(reply_text, lang=lang, stop_event=stop_event)
            if stop_event and stop_event.is_set():
                break
            tts_s = self.last_stats.get("tts_sec", 0.0)

            self._refresh_wake_window()
            if on_turn:
                on_turn(lang, text, reply_text, brain_s)
            else:
                print(f"You   [{lang}] (rec {rec_s}s | stt {stt_s}s via {stt_eng}): {text}")
                print(f"AASTRA[{lang}] (brain {brain_s}s | tts {tts_s}s): {reply_text}\n")

            if not (stop_event and stop_event.is_set()):
                time.sleep(0.2)


if __name__ == "__main__":
    voice = AastraVoice()

    def show_status(state: str) -> None:
        print(f"  [{state}]", flush=True)

    if voice.language is None:
        voice.select_language_interactive(on_status=show_status)

    try:
        if voice.mode == "cloud":
            ok = voice.run_live(on_status=show_status)
            if not ok and config.AUTO_FALLBACK_TO_LOCAL:
                voice.set_mode("local")
                voice.run_local_loop(on_status=show_status)
        else:
            voice.run_local_loop(on_status=show_status)
    except KeyboardInterrupt:
        print("\nStopped.")