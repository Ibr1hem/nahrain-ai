"""OpenRouter chat-completions client with main/fallback model and retries."""
import asyncio
import json
import logging
import time
from typing import Any, Optional

import httpx

from config import (
    OPENROUTER_API_KEY,
    OPENROUTER_APP_NAME,
    OPENROUTER_BASE_URL,
    OPENROUTER_FALLBACK_MODEL,
    OPENROUTER_MAIN_MODEL,
    OPENROUTER_MAX_RETRIES,
    OPENROUTER_SITE_URL,
    OPENROUTER_TIMEOUT_SECONDS,
)

logger = logging.getLogger(__name__)


class OpenRouterError(RuntimeError):
    pass


class OpenRouterNotConfigured(OpenRouterError):
    pass


# Retry on these — transient or upstream rate limits.
_RETRYABLE_STATUSES = {408, 425, 429, 500, 502, 503, 504}


class OpenRouterClient:
    """Async chat-completions client. Calls main model, falls back on hard failure.

    Holds a single long-lived httpx.AsyncClient so TCP+TLS handshakes amortise
    across calls. Open with open_session() at app startup, close with aclose()
    at shutdown. Lazy-creates the session if neither is called.
    """

    def __init__(
        self,
        api_key: Optional[str] = None,
        base_url: str = OPENROUTER_BASE_URL,
        main_model: str = OPENROUTER_MAIN_MODEL,
        fallback_model: str = OPENROUTER_FALLBACK_MODEL,
        timeout_seconds: float = OPENROUTER_TIMEOUT_SECONDS,
        max_retries: int = OPENROUTER_MAX_RETRIES,
    ) -> None:
        self.api_key = api_key if api_key is not None else OPENROUTER_API_KEY
        self.base_url = base_url.rstrip("/")
        self.main_model = main_model
        self.fallback_model = fallback_model
        self.timeout_seconds = timeout_seconds
        self.max_retries = max_retries
        self._session: Optional[httpx.AsyncClient] = None

    @property
    def is_configured(self) -> bool:
        return bool(self.api_key)

    def _get_session(self) -> httpx.AsyncClient:
        if self._session is None or self._session.is_closed:
            self._session = httpx.AsyncClient(
                timeout=httpx.Timeout(self.timeout_seconds, connect=10.0),
                limits=httpx.Limits(
                    max_keepalive_connections=8,
                    max_connections=16,
                    keepalive_expiry=60.0,
                ),
                http2=False,
            )
        return self._session

    async def open_session(self) -> None:
        """Eagerly create the shared httpx session at app startup."""
        self._get_session()

    async def aclose(self) -> None:
        if self._session is not None and not self._session.is_closed:
            await self._session.aclose()
        self._session = None

    async def chat(
        self,
        messages: list[dict[str, Any]],
        *,
        model: Optional[str] = None,
        temperature: float = 0.4,
        max_tokens: int = 1024,
        response_format: Optional[dict[str, Any]] = None,
        extra: Optional[dict[str, Any]] = None,
    ) -> dict[str, Any]:
        """Send chat completion. Returns {content, model, latency_ms, fallback_used}."""
        if not self.is_configured:
            raise OpenRouterNotConfigured("OPENROUTER_API_KEY is not set")

        primary = model or self.main_model
        tried: list[str] = []
        last_error: Optional[Exception] = None

        for candidate in [primary, self.fallback_model]:
            if not candidate or candidate in tried:
                continue
            tried.append(candidate)
            try:
                result = await self._call_with_retries(
                    candidate,
                    messages,
                    temperature=temperature,
                    max_tokens=max_tokens,
                    response_format=response_format,
                    extra=extra,
                )
                result["fallback_used"] = candidate != primary
                return result
            except OpenRouterError as e:
                last_error = e
                logger.warning("Model %s failed: %s", candidate, e)
                continue

        raise OpenRouterError(
            f"All models failed (tried={tried}): {last_error}"
        )

    async def _call_with_retries(
        self,
        model: str,
        messages: list[dict[str, Any]],
        *,
        temperature: float,
        max_tokens: int,
        response_format: Optional[dict[str, Any]],
        extra: Optional[dict[str, Any]],
    ) -> dict[str, Any]:
        delay = 0.5
        last_exc: Optional[Exception] = None
        for attempt in range(self.max_retries + 1):
            try:
                return await self._post_once(
                    model,
                    messages,
                    temperature=temperature,
                    max_tokens=max_tokens,
                    response_format=response_format,
                    extra=extra,
                )
            except OpenRouterError as e:
                last_exc = e
                if attempt >= self.max_retries or not getattr(e, "retryable", False):
                    raise
                logger.info(
                    "Retry %d/%d for model %s after %.2fs: %s",
                    attempt + 1,
                    self.max_retries,
                    model,
                    delay,
                    e,
                )
                await asyncio.sleep(delay)
                delay *= 2
        raise last_exc or OpenRouterError("Unknown retry failure")

    async def _post_once(
        self,
        model: str,
        messages: list[dict[str, Any]],
        *,
        temperature: float,
        max_tokens: int,
        response_format: Optional[dict[str, Any]],
        extra: Optional[dict[str, Any]],
    ) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "model": model,
            "messages": messages,
            "temperature": temperature,
            "max_tokens": max_tokens,
        }
        if response_format is not None:
            payload["response_format"] = response_format
        if extra:
            payload.update(extra)

        headers = {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json",
            "HTTP-Referer": OPENROUTER_SITE_URL,
            "X-Title": OPENROUTER_APP_NAME,
        }

        start = time.perf_counter()
        try:
            session = self._get_session()
            resp = await session.post(
                f"{self.base_url}/chat/completions",
                json=payload,
                headers=headers,
            )
        except httpx.TimeoutException as e:
            err = OpenRouterError(f"Timeout calling {model}: {e}")
            err.retryable = True  # type: ignore[attr-defined]
            raise err
        except httpx.HTTPError as e:
            err = OpenRouterError(f"HTTP error calling {model}: {e}")
            err.retryable = True  # type: ignore[attr-defined]
            raise err

        latency_ms = round((time.perf_counter() - start) * 1000, 1)

        if resp.status_code >= 400:
            body_snippet = resp.text[:500]
            err = OpenRouterError(
                f"OpenRouter {resp.status_code} ({model}): {body_snippet}"
            )
            err.retryable = resp.status_code in _RETRYABLE_STATUSES  # type: ignore[attr-defined]
            raise err

        try:
            data = resp.json()
        except ValueError as e:
            err = OpenRouterError(f"Invalid JSON from OpenRouter ({model}): {e}")
            err.retryable = False  # type: ignore[attr-defined]
            raise err

        choices = data.get("choices") or []
        if not choices:
            err = OpenRouterError(f"No choices in OpenRouter response ({model})")
            err.retryable = False  # type: ignore[attr-defined]
            raise err

        content = (choices[0].get("message") or {}).get("content") or ""
        logger.info(
            "openrouter ok model=%s latency_ms=%s tokens_in=%s tokens_out=%s",
            model,
            latency_ms,
            (data.get("usage") or {}).get("prompt_tokens"),
            (data.get("usage") or {}).get("completion_tokens"),
        )

        return {
            "content": content,
            "model": model,
            "latency_ms": latency_ms,
            "usage": data.get("usage") or {},
            "raw_finish_reason": choices[0].get("finish_reason"),
        }

    async def chat_stream(
        self,
        messages: list[dict[str, Any]],
        *,
        model: Optional[str] = None,
        temperature: float = 0.4,
        max_tokens: int = 512,
        extra: Optional[dict[str, Any]] = None,
    ):
        """Async generator that yields text chunks as OpenRouter streams them.

        Yields events of shape:
            {"type": "delta", "text": "..."}
            {"type": "done",  "model": "...", "latency_ms": ..., "usage": {...}, "fallback_used": bool}

        If both main and fallback models fail before any text is yielded, raises
        OpenRouterError. If a stream starts and then breaks mid-response, yields
        an {"type": "error"} event but doesn't raise (so the partial text is kept).
        """
        if not self.is_configured:
            raise OpenRouterNotConfigured("OPENROUTER_API_KEY is not set")

        primary = model or self.main_model
        tried: list[str] = []
        first_text_seen = False

        for candidate in [primary, self.fallback_model]:
            if not candidate or candidate in tried:
                continue
            tried.append(candidate)
            start = time.perf_counter()
            try:
                async for evt in self._stream_once(
                    candidate, messages,
                    temperature=temperature,
                    max_tokens=max_tokens,
                    extra=extra,
                ):
                    if evt.get("type") == "delta" and evt.get("text"):
                        first_text_seen = True
                    if evt.get("type") == "done":
                        evt = {
                            **evt,
                            "model": candidate,
                            "latency_ms": round((time.perf_counter() - start) * 1000, 1),
                            "fallback_used": candidate != primary,
                        }
                    yield evt
                return  # stream finished cleanly
            except OpenRouterError as e:
                if first_text_seen:
                    # Don't roll over to fallback after we've already sent text.
                    yield {"type": "error", "error": str(e), "model": candidate}
                    return
                logger.warning("Streaming model %s failed: %s", candidate, e)
                continue

        raise OpenRouterError(f"All streaming models failed (tried={tried})")

    async def _stream_once(
        self,
        model: str,
        messages: list[dict[str, Any]],
        *,
        temperature: float,
        max_tokens: int,
        extra: Optional[dict[str, Any]],
    ):
        payload: dict[str, Any] = {
            "model": model,
            "messages": messages,
            "temperature": temperature,
            "max_tokens": max_tokens,
            "stream": True,
        }
        if extra:
            payload.update(extra)

        headers = {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json",
            "HTTP-Referer": OPENROUTER_SITE_URL,
            "X-Title": OPENROUTER_APP_NAME,
            "Accept": "text/event-stream",
        }

        session = self._get_session()
        try:
            async with session.stream(
                "POST",
                f"{self.base_url}/chat/completions",
                json=payload,
                headers=headers,
            ) as resp:
                if resp.status_code >= 400:
                    body = (await resp.aread()).decode("utf-8", errors="replace")[:500]
                    err = OpenRouterError(
                        f"OpenRouter stream {resp.status_code} ({model}): {body}"
                    )
                    err.retryable = resp.status_code in _RETRYABLE_STATUSES  # type: ignore[attr-defined]
                    raise err

                buffer = ""
                async for chunk in resp.aiter_text():
                    buffer += chunk
                    while "\n\n" in buffer:
                        raw, buffer = buffer.split("\n\n", 1)
                        for line in raw.splitlines():
                            line = line.strip()
                            if not line.startswith("data:"):
                                continue
                            data = line[5:].strip()
                            if data == "[DONE]":
                                yield {"type": "done", "usage": {}}
                                return
                            try:
                                obj = json.loads(data)
                            except json.JSONDecodeError:
                                continue
                            usage = obj.get("usage")
                            choices = obj.get("choices") or []
                            if choices:
                                delta = (choices[0].get("delta") or {}).get("content")
                                if delta:
                                    yield {"type": "delta", "text": delta}
                                finish = choices[0].get("finish_reason")
                                if finish:
                                    yield {"type": "done", "usage": usage or {}, "finish_reason": finish}
                                    return
                yield {"type": "done", "usage": {}}
        except httpx.TimeoutException as e:
            err = OpenRouterError(f"Stream timeout calling {model}: {e}")
            err.retryable = True  # type: ignore[attr-defined]
            raise err
        except httpx.HTTPError as e:
            err = OpenRouterError(f"Stream HTTP error calling {model}: {e}")
            err.retryable = True  # type: ignore[attr-defined]
            raise err


openrouter_client = OpenRouterClient()
