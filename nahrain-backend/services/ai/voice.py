"""Voice transcription — calls any OpenAI-compatible /audio/transcriptions endpoint."""
import logging
import time
from typing import Any, Optional

import httpx

from config import (
    AI_ASR_MAX_AUDIO_BYTES,
    AI_ASR_MODEL,
    AI_ASR_PROVIDER_API_KEY,
    AI_ASR_PROVIDER_BASE_URL,
    AI_ASR_TIMEOUT_SECONDS,
)

logger = logging.getLogger(__name__)


class TranscriptionError(RuntimeError):
    pass


class TranscriptionUnavailable(TranscriptionError):
    pass


def is_configured() -> bool:
    return bool(AI_ASR_PROVIDER_API_KEY)


async def transcribe_audio(
    audio_bytes: bytes,
    *,
    filename: str = "audio.webm",
    content_type: str = "audio/webm",
    language: Optional[str] = None,
    prompt: Optional[str] = None,
) -> dict[str, Any]:
    """POST audio to the configured ASR provider and return {text, language, latency_ms, model}."""
    if not is_configured():
        raise TranscriptionUnavailable(
            "ASR provider is not configured. Set AI_ASR_PROVIDER_API_KEY (and optionally AI_ASR_MODEL)."
        )
    if not audio_bytes:
        raise TranscriptionError("audio is empty")
    if len(audio_bytes) > AI_ASR_MAX_AUDIO_BYTES:
        raise TranscriptionError(
            f"audio exceeds AI_ASR_MAX_AUDIO_BYTES ({AI_ASR_MAX_AUDIO_BYTES} bytes)"
        )

    url = AI_ASR_PROVIDER_BASE_URL.rstrip("/") + "/audio/transcriptions"
    headers = {"Authorization": f"Bearer {AI_ASR_PROVIDER_API_KEY}"}
    data: dict[str, Any] = {"model": AI_ASR_MODEL}
    if language:
        data["language"] = language
    if prompt:
        data["prompt"] = prompt
    files = {"file": (filename, audio_bytes, content_type)}

    start = time.perf_counter()
    try:
        async with httpx.AsyncClient(timeout=AI_ASR_TIMEOUT_SECONDS) as client:
            resp = await client.post(url, headers=headers, data=data, files=files)
    except httpx.HTTPError as e:
        raise TranscriptionError(f"ASR HTTP error: {e}") from e

    latency_ms = round((time.perf_counter() - start) * 1000, 1)

    if resp.status_code >= 400:
        snippet = resp.text[:500]
        raise TranscriptionError(f"ASR provider {resp.status_code}: {snippet}")

    try:
        body = resp.json()
    except ValueError as e:
        raise TranscriptionError(f"ASR returned non-JSON: {e}") from e

    text = (body.get("text") or "").strip()
    logger.info("asr ok model=%s latency_ms=%s chars=%s", AI_ASR_MODEL, latency_ms, len(text))
    return {
        "status": "ok",
        "text": text,
        "language": body.get("language") or language,
        "model": AI_ASR_MODEL,
        "latency_ms": latency_ms,
    }
