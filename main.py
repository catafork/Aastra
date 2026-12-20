"""Unified launcher for AASTRA (Python Voice/AI Backend + Express/React Frontend).

Usage:
    python main.py                 # Starts Python backend bridge + Express/Vite frontend together
    python main.py --backend-only  # Starts only the Python HTTP/SSE bridge
    python main.py --frontend-only # Starts only the Node Express/Vite frontend
    python main.py --dry-run       # Validates paths, voice models, config, and frontend files
    python main.py --mode local    # Force offline mode (Ollama + Whisper + Piper)
    python main.py --lang ne       # Default language ('en' or 'ne')
"""

from __future__ import annotations

import argparse
import os
from pathlib import Path
import shutil
import signal
import subprocess
import sys
import threading
import time
import urllib.request

from backend import config
from backend.server import AastraBridgeServer


def _find_npm() -> str | None:
    for candidate in ("npm.cmd", "npm"):
        found = shutil.which(candidate)
        if found:
            return found
    return None


def _wait_for_url(url: str, timeout: float = 10.0) -> bool:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        try:
            with urllib.request.urlopen(url, timeout=1.0) as resp:
                if resp.status < 500:
                    return True
        except Exception:
            time.sleep(0.25)
    return False


def run_dry_run() -> int:
    print("=== AASTRA Unified Health Check ===")
    checks: list[tuple[str, bool, str]] = [
        ("Env file", config.ENV_FILE.exists(), str(config.ENV_FILE)),
        ("DEEPGRAM_API_KEY set", bool(config.DEEPGRAM_API_KEY), "configured" if config.DEEPGRAM_API_KEY else "missing (will use local)"),
        ("Piper EN voice", config.PIPER_EN_MODEL.exists(), str(config.PIPER_EN_MODEL)),
        ("Piper NE voice", config.PIPER_NE_MODEL.exists(), str(config.PIPER_NE_MODEL)),
        ("Frontend dir", config.FRONTEND_DIR.is_dir(), str(config.FRONTEND_DIR)),
        ("Frontend package.json", (config.FRONTEND_DIR / "package.json").exists(), str(config.FRONTEND_DIR / "package.json")),
        ("Frontend server.ts", (config.FRONTEND_DIR / "server.ts").exists(), str(config.FRONTEND_DIR / "server.ts")),
        ("Frontend node_modules", (config.FRONTEND_DIR / "node_modules").is_dir(), "installed" if (config.FRONTEND_DIR / "node_modules").is_dir() else "run: npm install in frontend/"),
        ("npm available", _find_npm() is not None, _find_npm() or "not found"),
    ]
    failed = 0
    for label, ok, detail in checks:
        tag = "PASS" if ok else "WARN"
        if not ok and label in ("Frontend dir", "Frontend package.json", "Frontend server.ts"):
            tag = "FAIL"
            failed += 1
        print(f"  [{tag}] {label}: {detail}")

    return 1 if failed else 0


def start_frontend_process(backend_url: str, port: int, production: bool) -> subprocess.Popen[bytes]:
    npm = _find_npm()
    if not npm:
        raise RuntimeError("npm is not installed or not on PATH. Install Node.js to run the frontend.")

    frontend_dir: Path = config.FRONTEND_DIR
    if not (frontend_dir / "node_modules").is_dir():
        raise RuntimeError(f"frontend/node_modules missing. Run 'npm install' inside {frontend_dir}.")

    env = os.environ.copy()
    env["PORT"] = str(port)
    env["AASTRA_BACKEND_URL"] = backend_url
    if production:
        env["NODE_ENV"] = "production"
        cmd = [npm, "run", "start"]
    else:
        cmd = [npm, "run", "dev"]

    print(f"[launcher] Starting frontend ({'production' if production else 'dev'}) on http://localhost:{port} ...", flush=True)
    return subprocess.Popen(cmd, cwd=str(frontend_dir), env=env)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Unified AASTRA Backend + Frontend Launcher")
    parser.add_argument("--backend-only", action="store_true", help="Run only the Python backend bridge")
    parser.add_argument("--frontend-only", action="store_true", help="Run only the Express/React frontend")
    parser.add_argument("--dry-run", action="store_true", help="Validate project setup without starting servers")
    parser.add_argument("--eager", action="store_true", help="Initialize mic/engine immediately on startup")
    parser.add_argument("--production", action="store_true", help="Serve built frontend/dist via server.ts")
    parser.add_argument("--mode", choices=("cloud", "local"), default=None, help="AI engine mode override")
    parser.add_argument("--lang", choices=("en", "ne"), default=None, help="Default language ('en' or 'ne')")
    parser.add_argument("--backend-port", type=int, default=config.BACKEND_PORT, help="Python bridge port")
    parser.add_argument("--frontend-port", type=int, default=config.FRONTEND_PORT, help="Express/Vite port")
    args = parser.parse_args(argv)

    if args.dry_run:
        return run_dry_run()

    if args.backend_only and args.frontend_only:
        parser.error("Choose at most one of --backend-only or --frontend-only.")

    backend_url = f"http://{config.BACKEND_HOST}:{args.backend_port}"
    bridge: AastraBridgeServer | None = None
    backend_thread: threading.Thread | None = None
    frontend_proc: subprocess.Popen[bytes] | None = None
    stopping = threading.Event()

    def shutdown(*_args) -> None:
        if stopping.is_set():
            return
        stopping.set()
        print("\n[launcher] Shutting down AASTRA services...", flush=True)
        if frontend_proc is not None and frontend_proc.poll() is None:
            try:
                frontend_proc.terminate()
                frontend_proc.wait(timeout=5)
            except Exception:
                try:
                    frontend_proc.kill()
                except Exception:
                    pass
        if bridge is not None:
            bridge.shutdown()

    signal.signal(signal.SIGINT, shutdown)
    if hasattr(signal, "SIGTERM"):
        signal.signal(signal.SIGTERM, shutdown)

    try:
        if not args.frontend_only:
            bridge = AastraBridgeServer(
                host=config.BACKEND_HOST,
                port=args.backend_port,
                mode=args.mode,
                language=args.lang,
                lazy_engine=not args.eager,
            )
            if args.backend_only:
                bridge.serve_forever()
                return 0
            backend_thread = threading.Thread(
                target=bridge.serve_forever,
                name="aastra-backend-http",
                daemon=True,
            )
            backend_thread.start()
            if not _wait_for_url(f"{backend_url}/health", timeout=8.0):
                print("[launcher] Warning: backend health endpoint slow to respond.", flush=True)

        frontend_proc = start_frontend_process(
            backend_url=backend_url,
            port=args.frontend_port,
            production=args.production,
        )

        print(
            f"\nAASTRA is running!\n"
            f"  Frontend : http://localhost:{args.frontend_port}\n"
            f"  Backend  : {backend_url if not args.frontend_only else 'disabled'}\n"
            f"Press Ctrl+C to stop both services.\n",
            flush=True,
        )

        while not stopping.is_set():
            rc = frontend_proc.poll()
            if rc is not None:
                print(f"[launcher] Frontend exited with code {rc}.", flush=True)
                return rc
            time.sleep(0.5)
        return 0
    except KeyboardInterrupt:
        return 0
    finally:
        shutdown()


if __name__ == "__main__":
    raise SystemExit(main())
