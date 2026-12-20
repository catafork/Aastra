# AASTRA

AASTRA is a voice-controlled AI ledger and business assistant for small businesses, combining inventory, accounting (sales, sales returns, purchases, purchase returns, expenses, other income), customers/retailers with favorites, and cloud + offline voice AI.

## Project Structure

```text
Aastra/
├── main.py              # Unified launcher (starts Python backend + Express/React frontend together)
├── backend/             # Python voice/AI engine & HTTP/SSE bridge
│   ├── config.py        # Paths, audio/VAD settings, Cloud & Local model config
│   ├── brain.py         # Ollama (qwen3:4b) & Deepgram text-agent conversation brain
│   ├── deepgram_client.py # Deepgram Voice Agent WebSocket + Nova-3 STT / Flux TTS REST
│   ├── voice.py         # Deepgram Voice Agent WebSocket + Whisper/Piper local fallback
│   ├── tools.py         # Thread-safe tool registry
│   ├── engine.py        # UI-agnostic controller
│   └── server.py        # Stdlib HTTP + SSE bridge (default http://127.0.0.1:8765)
├── assets/voices/       # Local Piper TTS models (aastra.onnx, aastra_ne.onnx)
└── frontend/            # React 19 + Vite + Tailwind + Express API (http://localhost:3000)
    ├── server.ts        # Express API + Vite dev middleware + /api/aastra/* proxy
    ├── src/             # React application (exact UI preserved)
    └── public/assets/   # Static logos
```

## Setup

1. **Python backend** (already installed in `.venv`):
   ```powershell
   .\.venv\Scripts\python.exe main.py --dry-run
   ```
2. **Frontend dependencies** (one-time):
   ```powershell
   cd frontend
   npm install
   ```

## Run Both Backend & Frontend Simultaneously

From `Aastra/`:
```powershell
.\.venv\Scripts\python.exe main.py
```
This launches:
- **Frontend & Business API**: `http://localhost:3000`
- **Python Voice/AI Backend Bridge**: `http://127.0.0.1:8765` (proxied automatically under `/api/aastra/*`)

Useful flags:
- `--mode local` — force offline mode (Whisper + Ollama + Piper)
- `--backend-only` / `--frontend-only` — run one service independently
- `--production` — serve built `frontend/dist/` via `server.ts`
- `--dry-run` — verify paths, voice models, env, and frontend setup

## Hands-Free Wake Word

While voice mode is off, the Python bridge keeps a lightweight wake-word standby listener running on the microphone. Say **“Hey Astra”** (English) or **“हे आस्त्रा / अस्त्रा / आस्ट्रा / अस्ट्रा”** (Nepali) and AASTRA Voice turns on automatically — no button press needed. The command spoken right after the wake phrase (for example, *“Hey Astra, what are today's sales?”*) is handled in the same turn.

Set `AASTRA_WAKE_AUTO_ACTIVATE=false` in `Aastra/.env` to disable the standby listener.
