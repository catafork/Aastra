import os
import site
import sys
from pathlib import Path

# Avoid Hugging Face Windows symlink warnings and hf-xet stalls
os.environ.setdefault("HF_HUB_DISABLE_SYMLINKS_WARNING", "true")
os.environ.setdefault("HF_HUB_DISABLE_XET", "1")

# Keep DLL directory handles alive for the lifetime of the process on Windows
_DLL_DIR_HANDLES: list[object] = []


def register_nvidia_dlls() -> list[str]:
    """Expose pip-installed NVIDIA CUDA/cuDNN DLLs before importing CTranslate2."""
    if sys.platform != "win32":
        return []

    added: list[str] = []
    search_roots = {Path(sys.prefix) / "Lib" / "site-packages"}
    for sp in site.getsitepackages():
        search_roots.add(Path(sp))

    current_path = os.environ.get("PATH", "")
    for root in search_roots:
        nvidia_dir = root / "nvidia"
        if not nvidia_dir.is_dir():
            continue
        for bin_dir in sorted(nvidia_dir.glob("*/bin")):
            dir_str = str(bin_dir)
            if dir_str not in current_path:
                current_path = dir_str + os.pathsep + current_path
            if hasattr(os, "add_dll_directory"):
                try:
                    _DLL_DIR_HANDLES.append(os.add_dll_directory(dir_str))
                except OSError:
                    pass
            added.append(dir_str)

    os.environ["PATH"] = current_path
    return added


# Register immediately so any module importing config gets GPU DLLs automatically
register_nvidia_dlls()

# =============================================================================
# Project Paths (Aastra/backend/config.py -> PROJECT_ROOT = Aastra/)
# =============================================================================
BACKEND_DIR = Path(__file__).resolve().parent
PROJECT_ROOT = BACKEND_DIR.parent
BASE_DIR = PROJECT_ROOT
ASSETS_DIR = PROJECT_ROOT / "assets"
VOICES_DIR = ASSETS_DIR / "voices"
ENV_FILE = PROJECT_ROOT / ".env"
BACKEND_ENV_FILE = BACKEND_DIR / ".env"
ACTIVE_ENV_FILE = (
    ENV_FILE if ENV_FILE.exists() else (BACKEND_ENV_FILE if BACKEND_ENV_FILE.exists() else ENV_FILE)
)
FRONTEND_DIR = PROJECT_ROOT

# Unified Bridge / Server Ports
SQLITE_BACKEND_HOST = os.getenv("AASTRA_SQLITE_HOST", "127.0.0.1").strip() or "127.0.0.1"
SQLITE_BACKEND_PORT = int(os.getenv("AASTRA_SQLITE_PORT", "8000"))
BACKEND_HOST = os.getenv("AASTRA_BACKEND_HOST", "127.0.0.1").strip() or "127.0.0.1"
BACKEND_PORT = int(os.getenv("AASTRA_BACKEND_PORT", "8765"))
FRONTEND_PORT = int(os.getenv("PORT", "3000"))
FRONTEND_API_URL = os.getenv(
    "AASTRA_FRONTEND_URL", f"http://127.0.0.1:{FRONTEND_PORT}"
).strip().rstrip("/")

# Load root Aastra/.env and fallback backend/.env explicitly
try:
    from dotenv import load_dotenv

    if ENV_FILE.exists():
        load_dotenv(ENV_FILE)
    if BACKEND_ENV_FILE.exists():
        load_dotenv(BACKEND_ENV_FILE, override=False)
    if not ENV_FILE.exists() and not BACKEND_ENV_FILE.exists():
        load_dotenv()
except ImportError:
    pass


def _find_voice_file(filename: str) -> Path:
    """Locate a Piper voice file, prioritizing Aastra/assets/voices/."""
    candidates = [
        VOICES_DIR / filename,
        PROJECT_ROOT / "assets" / "voices" / filename,
        BACKEND_DIR / "assets" / "voices" / filename,
        BACKEND_DIR / filename,
        PROJECT_ROOT / "models" / filename,
        PROJECT_ROOT / "voices" / filename,
        PROJECT_ROOT / filename,
    ]
    for path in candidates:
        if path.exists():
            return path
    return VOICES_DIR / filename


# =============================================================================
# Operational Mode & Language Workflow
#   "cloud" -> Main mode (Deepgram Voice Agent WebSocket; auto-falls back to local)
#   "local" -> Backup mode (100% offline on RTX 5050 / CPU)
# =============================================================================
AASTRA_MODE = os.getenv("AASTRA_MODE", "cloud").strip().lower()
AUTO_FALLBACK_TO_LOCAL = True

# Leave empty ("") to ask user for English or Nepali on startup.
# Set AASTRA_LANG=en or AASTRA_LANG=ne to skip the startup picker.
DEFAULT_LANGUAGE = os.getenv("AASTRA_LANG", "en").strip().lower()

# Wake word gating ("Hey Astra" / "Aastra"). Off by default: the engine listens
# immediately when started from the frontend and stops when toggled off.
WAKE_WORD_ENABLED = os.getenv("AASTRA_WAKE_WORD", "false").strip().lower() in (
    "1",
    "true",
    "yes",
    "on",
)
WAKE_ACTIVE_TIMEOUT_SEC = float(os.getenv("AASTRA_WAKE_TIMEOUT_SEC", "20.0"))

# Always-on wake-word standby: while voice mode is off (engine not running), listen
# locally for "Hey Astra" in English or Nepali ("हे आस्त्रा" / "अस्त्रा") and turn the
# voice loop on automatically without pressing the button.
WAKE_WORD_AUTO_ACTIVATE = os.getenv("AASTRA_WAKE_AUTO_ACTIVATE", "true").strip().lower() in (
    "1",
    "true",
    "yes",
    "on",
)
WAKE_AUTO_LISTEN_TIMEOUT_SEC = float(os.getenv("AASTRA_WAKE_AUTO_LISTEN_TIMEOUT_SEC", "8.0"))
WAKE_AUTO_MAX_SPEECH_SEC = 5.0
WAKE_AUTO_SILENCE_SEC = 0.8

# Voice-command / typed-command language switching ("speak Nepali", "speak English", ...)
ENABLE_VOICE_LANG_SWITCH = True
VOICE_SELECT_SILENCE_SEC = 1.0
VOICE_SELECT_MAX_ATTEMPTS = 3

# =============================================================================
# Audio Input & Noise Suppression
# First matching MME device wins. NVIDIA Broadcast bypasses DeepFilterNet3.
# =============================================================================
SAMPLE_RATE = 16000
MIC_PRIORITY = [
    "Microphone (NVIDIA Broadcast)",
    "Headset (soundcore P31i)",
    "Microphone Array (Realtek",
]
TRIM_START_SECONDS = 0.20         # Drops Bluetooth / stream-open pop
PRE_ROLL_SECONDS = 0.30           # Keeps the onset of your first word cleanly
DEEPFILTER_ATTEN_LIM_DB = 20.0    # None = max suppression; 20.0 keeps consonants crisp

# Silence & noise-floor settings
AUTO_CALIBRATE_MIC = True
VAD_RMS_THRESHOLD = 0.015
MIN_SPEECH_SECONDS = 0.20

# Local Mode recording timings
SILENCE_DURATION_SEC = 1.5
TAIL_KEEP_SECONDS = 0.30
SPEECH_START_TIMEOUT_SEC = 10.0
MAX_SPEECH_SECONDS = 20.0

# Internal Silero VAD filter settings passed to faster-whisper (local fallback)
VAD_MIN_SILENCE_MS = 700
VAD_SPEECH_PAD_MS = 350

# =============================================================================
# Cloud Main — Deepgram Voice Agent (realtime STT + managed LLM + TTS over one WebSocket)
# =============================================================================
DEEPGRAM_API_KEY = (
    os.getenv("DEEPGRAM_API_KEY", "").strip()
    or os.getenv("AASTRA_DEEPGRAM_API_KEY", "").strip()
)
DEEPGRAM_AGENT_URL = os.getenv(
    "DEEPGRAM_AGENT_URL", "wss://agent.deepgram.com/v1/agent/converse"
).strip()
DEEPGRAM_API_BASE = "https://api.deepgram.com"

# Voice Agent models
DEEPGRAM_LISTEN_MODEL_EN = "flux-general-en"
DEEPGRAM_LISTEN_MODEL_NE = "nova-3"
DEEPGRAM_EOT_THRESHOLD = 0.8
DEEPGRAM_EAGER_EOT_THRESHOLD = 0.5
DEEPGRAM_EOT_TIMEOUT_MS = 5000
DEEPGRAM_LLM_PROVIDER = os.getenv("DEEPGRAM_LLM_PROVIDER", "groq").strip()
DEEPGRAM_LLM_MODEL = os.getenv("DEEPGRAM_LLM_MODEL", "openai/gpt-oss-20b").strip()
DEEPGRAM_LLM_TEMPERATURE = 0.4
DEEPGRAM_TTS_MODEL_EN = os.getenv("DEEPGRAM_TTS_MODEL", "flux-sienna-en").strip()
DEEPGRAM_TTS_MODEL_NE = "flux-ajay-hi"  # Deepgram has no Nepali voice; session audio is discarded and Piper speaks
DEEPGRAM_KEYTERMS = ["AASTRA"]
DEEPGRAM_FUNCTIONS_DEFER_UNTIL_EOT = True
DEEPGRAM_KEEPALIVE_SEC = float(os.getenv("DEEPGRAM_KEEPALIVE_SEC", "3"))
DEEPGRAM_CONNECT_TIMEOUT_SEC = float(os.getenv("DEEPGRAM_CONNECT_TIMEOUT_SEC", "18"))
DEEPGRAM_HANDSHAKE_TIMEOUT_SEC = 15.0

CLOUD_LIVE_LABEL = "deepgram-voice-agent"
CLOUD_LIVE_IN_RATE = 16000        # 16 kHz mono 16-bit little-endian PCM
CLOUD_LIVE_OUT_RATE = 24000       # 24 kHz mono 16-bit little-endian PCM
CLOUD_LIVE_CHUNK_MS = 100
CLOUD_LIVE_SILENCE_SEC = 0.8
CLOUD_LIVE_REPLY_TIMEOUT_SEC = 15.0
CLOUD_LIVE_MAX_RECONNECTS = 4

# Single-shot Cloud helpers (Nova-3 REST STT, Flux TTS REST, text-agent turns)
DEEPGRAM_STT_MODEL = "nova-3"
DEEPGRAM_STT_LANG_EN = "en"
DEEPGRAM_STT_LANG_NE = "ne"
DEEPGRAM_TTS_SAMPLE_RATE = CLOUD_LIVE_OUT_RATE
DEEPGRAM_TTS_MAX_CHARS = 1900
DEEPGRAM_TEXT_TIMEOUT_SEC = 45.0

# =============================================================================
# Local Backup (100% Offline — Lazy-loaded in Cloud Mode until needed)
# =============================================================================
LOCAL_STT_MODEL = "DontHash/neptrans-v4-ct2"
LOCAL_STT_REVISION = "v4.0.0"
LOCAL_STT_DEVICE = "cuda"
LOCAL_STT_COMPUTE_GPU = "float16"
LOCAL_STT_COMPUTE_CPU = "int8"
LOCAL_STT_BEAM_SIZE = 1

# Local Piper TTS voices (backend/assets/voices/)
PIPER_EN_MODEL = _find_voice_file("aastra.onnx")
PIPER_NE_MODEL = _find_voice_file("aastra_ne.onnx")

# Local LLM (Ollama native /api/chat)
OLLAMA_HOST = os.getenv("OLLAMA_HOST", "http://localhost:11434").rstrip("/")
OLLAMA_MODEL = os.getenv("OLLAMA_MODEL", "qwen3:4b")
OLLAMA_THINK = False              # Sent top-level (NOT inside options) for low latency
OLLAMA_TEMPERATURE = 0.4
OLLAMA_NUM_PREDICT = 220
OLLAMA_KEEP_ALIVE = "5m"
OLLAMA_TIMEOUT_SEC = 45.0
OLLAMA_MAX_HISTORY_TURNS = 10     # Kept per session (user + assistant pairs)
OLLAMA_MAX_TOOL_ROUNDS = 4