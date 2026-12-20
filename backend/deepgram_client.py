"""Deepgram REST + Voice Agent WebSocket helpers for AASTRA cloud mode."""

from __future__ import annotations

import asyncio
import json
import time
from typing import Any, Callable

import requests

try:
    from . import config
except ImportError:
    import config


class DeepgramError(RuntimeError):
    pass


_SESSION = requests.Session()
_RETRYABLE_STATUS = {408, 429, 500, 502, 503, 504}


def _auth_headers() -> dict[str, str]:
    if not config.DEEPGRAM_API_KEY:
        raise DeepgramError("DEEPGRAM_API_KEY is missing (add it to Aastra/.env).")
    return {"Authorization": f"Token {config.DEEPGRAM_API_KEY}"}


def _post_with_retry(url: str, *, retries: int = 2, **kwargs: Any) -> requests.Response:
    last_error: Exception | None = None
    for attempt in range(retries + 1):
        try:
            resp = _SESSION.post(url, **kwargs)
        except requests.RequestException as exc:
            last_error = exc
        else:
            if resp.status_code not in _RETRYABLE_STATUS:
                return resp
            last_error = DeepgramError(
                f"Deepgram HTTP {resp.status_code}: {resp.text[:300]}"
            )
        if attempt < retries:
            time.sleep(0.6 * (attempt + 1))
    if isinstance(last_error, DeepgramError):
        raise last_error
    raise DeepgramError(f"Deepgram request failed: {last_error}")


def parse_arguments(raw: Any) -> dict[str, Any]:
    if isinstance(raw, dict):
        return raw
    if isinstance(raw, str) and raw.strip():
        try:
            parsed = json.loads(raw)
            return parsed if isinstance(parsed, dict) else {}
        except json.JSONDecodeError:
            return {}
    return {}


def transcribe_wav(wav_bytes: bytes, language: str) -> str:
    """Single-shot pre-recorded transcription via Nova-3 (REST)."""
    params: dict[str, Any] = {
        "model": config.DEEPGRAM_STT_MODEL,
        "language": language,
        "smart_format": "true",
    }
    if config.DEEPGRAM_KEYTERMS:
        params["keyterm"] = list(config.DEEPGRAM_KEYTERMS)
    resp = _post_with_retry(
        f"{config.DEEPGRAM_API_BASE}/v1/listen",
        params=params,
        headers={**_auth_headers(), "Content-Type": "audio/wav"},
        data=wav_bytes,
        timeout=60,
    )
    if resp.status_code != 200:
        raise DeepgramError(f"Deepgram STT HTTP {resp.status_code}: {resp.text[:300]}")
    data = resp.json()
    channels = (data.get("results") or {}).get("channels") or []
    if not channels:
        return ""
    alternatives = channels[0].get("alternatives") or []
    return str((alternatives[0] if alternatives else {}).get("transcript") or "").strip()


def _split_tts_chunks(text: str, limit: int) -> list[str]:
    if len(text) <= limit:
        return [text]
    chunks: list[str] = []
    remaining = text
    while len(remaining) > limit:
        cut = max(remaining.rfind(" ", 0, limit), remaining.rfind("\n", 0, limit))
        if cut <= 0:
            cut = limit
        chunks.append(remaining[:cut].strip())
        remaining = remaining[cut:].strip()
    if remaining:
        chunks.append(remaining)
    return chunks


def speak_pcm(text: str, model: str, sample_rate: int | None = None) -> bytes:
    """Single-shot Flux TTS via REST, returning raw linear16 PCM."""
    rate = sample_rate or config.DEEPGRAM_TTS_SAMPLE_RATE
    pcm_parts: list[bytes] = []
    for chunk in _split_tts_chunks(text, config.DEEPGRAM_TTS_MAX_CHARS):
        resp = _post_with_retry(
            f"{config.DEEPGRAM_API_BASE}/v2/speak",
            params={"model": model, "encoding": "linear16", "sample_rate": rate},
            headers={**_auth_headers(), "Content-Type": "application/json"},
            json={"text": chunk},
            timeout=60,
        )
        if resp.status_code != 200:
            raise DeepgramError(f"Deepgram TTS HTTP {resp.status_code}: {resp.text[:300]}")
        pcm_parts.append(resp.content)
    return b"".join(pcm_parts)


def build_listen_provider(lang: str) -> dict[str, Any]:
    provider: dict[str, Any] = {"type": "deepgram"}
    if lang == "ne":
        provider["model"] = config.DEEPGRAM_LISTEN_MODEL_NE
        provider["language"] = config.DEEPGRAM_STT_LANG_NE
    else:
        provider["model"] = config.DEEPGRAM_LISTEN_MODEL_EN
        provider["version"] = "v2"
        provider["eot_threshold"] = config.DEEPGRAM_EOT_THRESHOLD
        provider["eager_eot_threshold"] = config.DEEPGRAM_EAGER_EOT_THRESHOLD
        provider["eot_timeout_ms"] = config.DEEPGRAM_EOT_TIMEOUT_MS
    if config.DEEPGRAM_KEYTERMS:
        provider["keyterms"] = list(config.DEEPGRAM_KEYTERMS)
    return provider


def build_settings(
    lang: str,
    prompt: str,
    functions: list[dict[str, Any]] | None = None,
    context_messages: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    think: dict[str, Any] = {
        "provider": {
            "type": config.DEEPGRAM_LLM_PROVIDER,
            "model": config.DEEPGRAM_LLM_MODEL,
            "temperature": config.DEEPGRAM_LLM_TEMPERATURE,
        },
        "prompt": prompt,
    }
    if functions:
        think["functions"] = functions
    agent: dict[str, Any] = {
        "listen": {"provider": build_listen_provider(lang)},
        "think": think,
        "speak": {
            "provider": {
                "type": "deepgram",
                "version": "v2",
                "model": (
                    config.DEEPGRAM_TTS_MODEL_NE if lang == "ne" else config.DEEPGRAM_TTS_MODEL_EN
                ),
            }
        },
    }
    if context_messages:
        agent["context"] = {"messages": context_messages}
    return {
        "type": "Settings",
        "audio": {
            "input": {"encoding": "linear16", "sample_rate": config.CLOUD_LIVE_IN_RATE},
            "output": {
                "encoding": "linear16",
                "sample_rate": config.CLOUD_LIVE_OUT_RATE,
                "container": "none",
            },
        },
        "agent": agent,
    }


async def connect_agent(settings: dict[str, Any]):
    """Open the Voice Agent WebSocket and complete the Welcome -> Settings -> SettingsApplied handshake."""
    import websockets

    connect_timeout = config.DEEPGRAM_CONNECT_TIMEOUT_SEC
    handshake_timeout = config.DEEPGRAM_HANDSHAKE_TIMEOUT_SEC
    ws = await websockets.connect(
        config.DEEPGRAM_AGENT_URL,
        additional_headers=_auth_headers(),
        open_timeout=connect_timeout,
        close_timeout=3,
    )
    try:
        welcome_raw = await asyncio.wait_for(ws.recv(), timeout=handshake_timeout)
        if isinstance(welcome_raw, str):
            try:
                welcome = json.loads(welcome_raw)
            except json.JSONDecodeError:
                welcome = {}
            if welcome.get("type") == "Error":
                raise DeepgramError(
                    f"{welcome.get('code')}: {welcome.get('description')}"
                )
        await ws.send(json.dumps(settings))
        loop = asyncio.get_running_loop()
        deadline = loop.time() + handshake_timeout
        while True:
            remaining = deadline - loop.time()
            if remaining <= 0:
                raise DeepgramError("Timed out waiting for Deepgram SettingsApplied.")
            raw = await asyncio.wait_for(ws.recv(), timeout=remaining)
            if isinstance(raw, bytes):
                continue
            msg = json.loads(raw)
            mtype = msg.get("type")
            if mtype == "SettingsApplied":
                return ws
            if mtype == "Error":
                raise DeepgramError(f"{msg.get('code')}: {msg.get('description')}")
    except BaseException:
        try:
            await ws.close()
        except Exception:
            pass
        raise


async def _run_text_turn_async(
    user_text: str,
    lang: str,
    prompt: str,
    functions: list[dict[str, Any]],
    execute_function: Callable[[str, dict[str, Any]], dict[str, Any]],
    context_messages: list[dict[str, Any]] | None,
    timeout: float,
) -> str:
    settings = build_settings(
        lang=lang,
        prompt=prompt,
        functions=functions,
        context_messages=context_messages,
    )
    ws = await connect_agent(settings)
    try:
        await ws.send(json.dumps({"type": "InjectUserMessage", "content": user_text}))
        loop = asyncio.get_running_loop()
        deadline = loop.time() + timeout
        reply_parts: list[str] = []
        while True:
            remaining = deadline - loop.time()
            if remaining <= 0:
                raise DeepgramError("Timed out waiting for Deepgram agent reply.")
            try:
                raw = await asyncio.wait_for(ws.recv(), timeout=remaining)
            except asyncio.TimeoutError as exc:
                raise DeepgramError("Timed out waiting for Deepgram agent reply.") from exc
            if isinstance(raw, bytes):
                continue
            msg = json.loads(raw)
            mtype = msg.get("type")
            if mtype == "ConversationText" and msg.get("role") == "assistant":
                content = str(msg.get("content") or "").strip()
                if content:
                    reply_parts.append(content)
            elif mtype == "FunctionCallRequest":
                for fn in msg.get("functions") or []:
                    if not fn.get("client_side"):
                        continue
                    fn_name = str(fn.get("name") or "")
                    fn_args = parse_arguments(fn.get("arguments"))
                    result = await asyncio.to_thread(execute_function, fn_name, fn_args)
                    response: dict[str, Any] = {
                        "type": "FunctionCallResponse",
                        "id": fn.get("id"),
                        "name": fn_name,
                        "content": json.dumps(result, ensure_ascii=False),
                    }
                    if fn.get("thought_signature"):
                        response["thought_signature"] = fn["thought_signature"]
                    await ws.send(json.dumps(response))
            elif mtype == "AgentAudioDone":
                return " ".join(reply_parts).strip()
            elif mtype == "Error":
                raise DeepgramError(f"{msg.get('code')}: {msg.get('description')}")
    finally:
        try:
            await ws.close()
        except Exception:
            pass


def run_text_turn(
    user_text: str,
    lang: str,
    prompt: str,
    functions: list[dict[str, Any]],
    execute_function: Callable[[str, dict[str, Any]], dict[str, Any]],
    context_messages: list[dict[str, Any]] | None = None,
    timeout: float | None = None,
) -> str:
    """Run one text turn through a short-lived Voice Agent session (LLM + tools)."""
    return asyncio.run(
        _run_text_turn_async(
            user_text=user_text,
            lang=lang,
            prompt=prompt,
            functions=functions,
            execute_function=execute_function,
            context_messages=context_messages,
            timeout=timeout or config.DEEPGRAM_TEXT_TIMEOUT_SEC,
        )
    )
