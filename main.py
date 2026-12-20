"""Unified launcher for AASTRA (SQLite FastAPI Backend + Voice Bridge + Express/React Frontend).

Usage:
    python main.py                 # Starts SQLite FastAPI (8000) + Voice Bridge (8765) + Express/Vite (3000)
    python main.py --backend-only  # Starts only the SQLite FastAPI + Python voice bridge
    python main.py --frontend-only # Starts only the Node Express/Vite frontend
    python main.py --dry-run       # Validates paths, env, Python deps, SQLite backend, and frontend setup
    python main.py --mode local    # Force offline voice mode (Ollama + Whisper + Piper)
    python main.py --lang ne       # Default voice language ('en' or 'ne')
"""

from __future__ import annotations

import argparse
import importlib.util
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


def _find_npm() -> str | None:
    for candidate in ("npm.cmd", "npm"):
        found = shutil.which(candidate)
        if found:
            return found
    return None


def _find_sqlite_backend_command(host: str, port: int) -> tuple[list[str], str] | None:
    backend_dir = config.BACKEND_DIR
    venv_uvicorn_unix = backend_dir / ".venv" / "bin" / "uvicorn"
    venv_uvicorn_win = backend_dir / ".venv" / "Scripts" / "uvicorn.exe"
    for candidate in (venv_uvicorn_unix, venv_uvicorn_win):
        if candidate.exists():
            return (
                [str(candidate), "aastra.main:app", "--host", host, "--port", str(port)],
                str(candidate),
            )

    uv = shutil.which("uv")
    if uv:
        return (
            [uv, "run", "--no-sync", "uvicorn", "aastra.main:app", "--host", host, "--port", str(port)],
            f"{uv} run uvicorn",
        )

    if importlib.util.find_spec("uvicorn") is not None:
        return (
            [sys.executable, "-m", "uvicorn", "aastra.main:app", "--host", host, "--port", str(port)],
            f"{sys.executable} -m uvicorn",
        )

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


def _is_url_healthy(url: str) -> bool:
    try:
        with urllib.request.urlopen(url, timeout=1.0) as resp:
            return 200 <= resp.status < 300
    except Exception:
        return False


def run_dry_run() -> int:
    print("=== AASTRA Unified Health Check ===")
    env_ok = config.ENV_FILE.exists() or config.BACKEND_ENV_FILE.exists()
    env_detail = ", ".join(
        str(p) for p in (config.ENV_FILE, config.BACKEND_ENV_FILE) if p.exists()
    ) or f"missing ({config.ENV_FILE} or {config.BACKEND_ENV_FILE})"

    sqlite_cmd = _find_sqlite_backend_command(config.SQLITE_BACKEND_HOST, config.SQLITE_BACKEND_PORT)
    sqlite_app_ok = (config.BACKEND_DIR / "aastra" / "main.py").exists()
    sqlite_db_path = config.BACKEND_DIR / "aastra.db"

    missing_voice_pkgs = [
        pkg
        for pkg in ("requests", "sounddevice", "numpy")
        if importlib.util.find_spec(pkg) is None
    ]

    checks: list[tuple[str, bool, str, bool]] = [
        ("Env file", env_ok, env_detail, False),
        (
            "DEEPGRAM_API_KEY set",
            bool(config.DEEPGRAM_API_KEY),
            "configured" if config.DEEPGRAM_API_KEY else "missing (will use local voice mode)",
            False,
        ),
        ("Piper EN voice", config.PIPER_EN_MODEL.exists(), str(config.PIPER_EN_MODEL), False),
        ("Piper NE voice", config.PIPER_NE_MODEL.exists(), str(config.PIPER_NE_MODEL), False),
        (
            "Voice Python deps",
            len(missing_voice_pkgs) == 0,
            "ready" if not missing_voice_pkgs else f"missing {', '.join(missing_voice_pkgs)} (pip install -r requirements.txt)",
            False,
        ),
        ("SQLite FastAPI app", sqlite_app_ok, str(config.BACKEND_DIR / "aastra" / "main.py"), True),
        (
            "SQLite uvicorn runner",
            sqlite_cmd is not None,
            sqlite_cmd[1] if sqlite_cmd else "missing (run: uv sync in backend/)",
            True,
        ),
        (
            "SQLite database",
            sqlite_db_path.exists(),
            str(sqlite_db_path) if sqlite_db_path.exists() else f"{sqlite_db_path} (will auto-create on start)",
            False,
        ),
        ("Frontend dir (repo root)", config.FRONTEND_DIR.is_dir(), str(config.FRONTEND_DIR), True),
        (
            "Frontend package.json",
            (config.FRONTEND_DIR / "package.json").exists(),
            str(config.FRONTEND_DIR / "package.json"),
            True,
        ),
        (
            "Frontend server.ts",
            (config.FRONTEND_DIR / "server.ts").exists(),
            str(config.FRONTEND_DIR / "server.ts"),
            True,
        ),
        (
            "Frontend node_modules",
            (config.FRONTEND_DIR / "node_modules").is_dir(),
            "installed"
            if (config.FRONTEND_DIR / "node_modules").is_dir()
            else f"missing (run: npm install in {config.FRONTEND_DIR})",
            False,
        ),
        ("npm available", _find_npm() is not None, _find_npm() or "not found", False),
    ]

    failed = 0
    for label, ok, detail, required in checks:
        tag = "PASS" if ok else ("FAIL" if required else "WARN")
        if not ok and required:
            failed += 1
        print(f"  [{tag}] {label}: {detail}")

    return 1 if failed else 0


def start_sqlite_backend_process(host: str, port: int) -> subprocess.Popen[bytes] | None:
    sqlite_url = f"http://{host}:{port}"
    if _is_url_healthy(f"{sqlite_url}/health"):
        print(f"[launcher] SQLite FastAPI backend already running at {sqlite_url}", flush=True)
        return None

    found = _find_sqlite_backend_command(host, port)
    if not found:
        raise RuntimeError(
            "Cannot locate uvicorn for backend/aastra. Run 'uv sync' inside backend/ or install uvicorn."
        )

    cmd, runner = found
    print(f"[launcher] Starting SQLite FastAPI backend ({runner}) on {sqlite_url} ...", flush=True)
    return subprocess.Popen(cmd, cwd=str(config.BACKEND_DIR), env=os.environ.copy())


def start_frontend_process(
    sqlite_url: str,
    voice_url: str,
    port: int,
    production: bool,
    managed_sqlite: bool,
) -> subprocess.Popen[bytes]:
    npm = _find_npm()
    if not npm:
        raise RuntimeError("npm is not installed or not on PATH. Install Node.js to run the frontend.")

    frontend_dir: Path = config.FRONTEND_DIR
    if not (frontend_dir / "node_modules").is_dir():
        raise RuntimeError(f"node_modules missing. Run 'npm install' inside {frontend_dir}.")

    env = os.environ.copy()
    env["PORT"] = str(port)
    env["AASTRA_BACKEND_URL"] = sqlite_url
    env["AASTRA_VOICE_BACKEND_URL"] = voice_url
    if managed_sqlite:
        env["AASTRA_AUTO_START_BACKEND"] = "false"
        env["AASTRA_AUTO_START_VOICE"] = "false"

    if production:
        env["NODE_ENV"] = "production"
        cmd = [npm, "run", "start"]
    else:
        cmd = [npm, "run", "dev"]

    print(
        f"[launcher] Starting frontend ({'production' if production else 'dev'}) on http://localhost:{port} ...",
        flush=True,
    )
    return subprocess.Popen(cmd, cwd=str(frontend_dir), env=env)


def _terminate_proc(proc: subprocess.Popen[bytes] | None) -> None:
    if proc is None or proc.poll() is not None:
        return
    try:
        proc.terminate()
        proc.wait(timeout=5)
    except Exception:
        try:
            proc.kill()
        except Exception:
            pass


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Unified AASTRA SQLite + Voice + Frontend Launcher")
    parser.add_argument("--backend-only", action="store_true", help="Run only the Python SQLite + voice backends")
    parser.add_argument("--frontend-only", action="store_true", help="Run only the Express/React frontend")
    parser.add_argument("--dry-run", action="store_true", help="Validate project setup without starting servers")
    parser.add_argument("--eager", action="store_true", help="Initialize mic/engine immediately on startup")
    parser.add_argument("--production", action="store_true", help="Serve built dist/ via server.ts")
    parser.add_argument("--mode", choices=("cloud", "local"), default=None, help="Voice AI engine mode override")
    parser.add_argument("--lang", choices=("en", "ne"), default=None, help="Default voice language ('en' or 'ne')")
    parser.add_argument(
        "--sqlite-port",
        type=int,
        default=config.SQLITE_BACKEND_PORT,
        help="SQLite FastAPI backend port (default: 8000)",
    )
    parser.add_argument(
        "--backend-port",
        "--voice-port",
        dest="backend_port",
        type=int,
        default=config.BACKEND_PORT,
        help="Python voice bridge port (default: 8765)",
    )
    parser.add_argument(
        "--frontend-port",
        type=int,
        default=config.FRONTEND_PORT,
        help="Express/Vite port (default: 3000)",
    )
    args = parser.parse_args(argv)

    if args.dry_run:
        return run_dry_run()

    if args.backend_only and args.frontend_only:
        parser.error("Choose at most one of --backend-only or --frontend-only.")

    sqlite_url = f"http://{config.SQLITE_BACKEND_HOST}:{args.sqlite_port}"
    voice_url = f"http://{config.BACKEND_HOST}:{args.backend_port}"
    config.FRONTEND_API_URL = f"http://127.0.0.1:{args.frontend_port}"

    bridge = None
    sqlite_proc: subprocess.Popen[bytes] | None = None
    frontend_proc: subprocess.Popen[bytes] | None = None
    stopping = threading.Event()

    def shutdown(*_args) -> None:
        if stopping.is_set():
            return
        stopping.set()
        print("\n[launcher] Shutting down AASTRA services...", flush=True)
        _terminate_proc(frontend_proc)
        _terminate_proc(sqlite_proc)
        if bridge is not None:
            bridge.shutdown()

    signal.signal(signal.SIGINT, shutdown)
    if hasattr(signal, "SIGTERM"):
        signal.signal(signal.SIGTERM, shutdown)

    try:
        if not args.frontend_only:
            sqlite_proc = start_sqlite_backend_process(
                host=config.SQLITE_BACKEND_HOST,
                port=args.sqlite_port,
            )
            if not _wait_for_url(f"{sqlite_url}/health", timeout=15.0):
                print("[launcher] Warning: SQLite FastAPI health endpoint slow to respond.", flush=True)

            from backend.server import AastraBridgeServer

            bridge = AastraBridgeServer(
                host=config.BACKEND_HOST,
                port=args.backend_port,
                mode=args.mode,
                language=args.lang,
                lazy_engine=not args.eager,
            )
            if args.backend_only:
                print(
                    f"\nAASTRA backends are running!\n"
                    f"  SQLite FastAPI : {sqlite_url}\n"
                    f"  Voice Bridge   : {voice_url}\n"
                    f"Press Ctrl+C to stop both services.\n",
                    flush=True,
                )
                bridge.serve_forever()
                return 0

            backend_thread = threading.Thread(
                target=bridge.serve_forever,
                name="aastra-voice-bridge-http",
                daemon=True,
            )
            backend_thread.start()
            if not _wait_for_url(f"{voice_url}/health", timeout=8.0):
                print("[launcher] Warning: voice bridge health endpoint slow to respond.", flush=True)

        frontend_proc = start_frontend_process(
            sqlite_url=sqlite_url,
            voice_url=voice_url,
            port=args.frontend_port,
            production=args.production,
            managed_sqlite=not args.frontend_only,
        )

        print(
            f"\nAASTRA is running!\n"
            f"  Frontend       : http://localhost:{args.frontend_port}\n"
            f"  SQLite FastAPI : {sqlite_url if not args.frontend_only else 'auto/external'}\n"
            f"  Voice Bridge   : {voice_url if not args.frontend_only else 'disabled'}\n"
            f"Press Ctrl+C to stop all services.\n",
            flush=True,
        )

        while not stopping.is_set():
            rc = frontend_proc.poll()
            if rc is not None:
                print(f"[launcher] Frontend exited with code {rc}.", flush=True)
                return rc
            if sqlite_proc is not None and sqlite_proc.poll() is not None:
                print(
                    f"[launcher] Warning: SQLite FastAPI exited with code {sqlite_proc.returncode}.",
                    flush=True,
                )
                sqlite_proc = None
            time.sleep(0.5)
        return 0
    except KeyboardInterrupt:
        return 0
    finally:
        shutdown()


if __name__ == "__main__":
    raise SystemExit(main())
