"""AI providers behind one small interface (Phase 6).

Only what was checked against the provider's own documentation and source is used:
- FreeLLMAPI (github.com/tashfeenahmed/freellmapi): OpenAI-compatible `/v1/chat/completions` and
  `/v1/models`, `Authorization: Bearer <unified key>`; a wrong key answers 401
  `authentication_error`; an upstream failure 502 `provider_error`; when every free provider is
  busy it answers with an error status and `Retry-After`. Model "auto" lets its router choose.
- Any other server exposing the same OpenAI-compatible API (`openai_compatible`).

Plain `urllib` (standard library): no new dependency. Agents never call this module directly;
they go through `app.ai.client.complete`, which adds the pause, limits and the execution log.
"""

from __future__ import annotations

import json
import socket
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass, field
from typing import Any, Protocol

from app import __version__

USER_AGENT = f"PrimeBitWeb-AI-Company-OS/{__version__}"
MAX_RESPONSE_BYTES = 2_000_000
LOOPBACK = {"localhost", "127.0.0.1", "::1"}

# A provider on this computer (FreeLLMAPI's desktop app) is always reached directly: a proxy set in
# Windows' Internet settings must not swallow or delay requests to 127.0.0.1. Remote providers still
# follow the system proxy settings.
_DIRECT = urllib.request.build_opener(urllib.request.ProxyHandler({}))
_SYSTEM = urllib.request.build_opener()


class ProviderError(Exception):
    """A failure talking to the provider, with a stable code for the API and the interface."""

    def __init__(self, code: str, message: str, *, http_status: int | None = None, retry_after: int | None = None):
        super().__init__(message)
        self.code, self.message, self.http_status, self.retry_after = code, message, http_status, retry_after


@dataclass
class Usage:
    prompt_tokens: int | None = None
    completion_tokens: int | None = None
    total_tokens: int | None = None


@dataclass
class ProviderReply:
    text: str
    model: str | None
    usage: Usage | None
    http_status: int
    latency_ms: int
    raw_finish_reason: str | None = None
    extra: dict[str, Any] = field(default_factory=dict)


class Provider(Protocol):
    name: str

    def chat(self, *, model: str, messages: list[dict[str, str]], max_tokens: int, temperature: float | None,
             json_mode: bool, timeout: float) -> ProviderReply: ...

    def list_models(self, *, timeout: float) -> list[dict[str, Any]]: ...


def redact(text: str, secret: str) -> str:
    """Remove the key (and anything that looks like a bearer token) from text we keep or show."""
    if secret:
        text = text.replace(secret, "[hidden]")
    return text


def _short(text: str, limit: int = 300) -> str:
    text = " ".join(str(text).split())
    return text if len(text) <= limit else text[: limit - 1] + "…"


class OpenAICompatibleProvider:
    """FreeLLMAPI or any server with the OpenAI chat-completions API."""

    def __init__(self, name: str, base_url: str, api_key: str = ""):
        if not base_url:
            raise ProviderError("ai_not_configured", "AI_BASE_URL is not set")
        self.name = name
        self.base_url = base_url.rstrip("/")
        self._key = api_key or ""

    # --- HTTP ---------------------------------------------------------------------------------

    def _request(self, method: str, path: str, body: dict[str, Any] | None, timeout: float) -> tuple[int, Any, int]:
        url = f"{self.base_url}{path}"
        data = json.dumps(body).encode("utf-8") if body is not None else None
        headers = {"Accept": "application/json", "User-Agent": USER_AGENT}
        if data is not None:
            headers["Content-Type"] = "application/json"
        if self._key:
            headers["Authorization"] = f"Bearer {self._key}"
        req = urllib.request.Request(url, data=data, headers=headers, method=method)
        started = time.monotonic()
        try:
            opener = _DIRECT if (urllib.parse.urlsplit(url).hostname or "").lower() in LOOPBACK else _SYSTEM
            with opener.open(req, timeout=timeout) as res:
                raw = res.read(MAX_RESPONSE_BYTES + 1)
                status = res.status
        except urllib.error.HTTPError as e:
            latency = int((time.monotonic() - started) * 1000)
            try:
                err = self._http_error(e, latency)
            finally:
                e.close()  # the error response keeps the connection open until closed
            raise err from None
        except (TimeoutError, socket.timeout):
            raise ProviderError("ai_timeout", f"No answer from the AI provider within {timeout:g} seconds") from None
        except urllib.error.URLError as e:
            reason = e.reason
            if isinstance(reason, (TimeoutError, socket.timeout)):
                raise ProviderError("ai_timeout", f"No answer from the AI provider within {timeout:g} seconds") from None
            raise ProviderError("ai_unreachable", f"Cannot reach the AI provider at {self.public_url} ({_short(reason, 120)})") from None
        except (ConnectionError, OSError) as e:
            raise ProviderError("ai_unreachable", f"Cannot reach the AI provider at {self.public_url} ({_short(e, 120)})") from None
        latency = int((time.monotonic() - started) * 1000)
        if len(raw) > MAX_RESPONSE_BYTES:
            raise ProviderError("ai_bad_response", "The AI provider's answer is too large", http_status=status)
        try:
            return status, json.loads(raw.decode("utf-8")), latency
        except (UnicodeDecodeError, json.JSONDecodeError):
            raise ProviderError("ai_bad_response", "The AI provider did not answer with JSON", http_status=status) from None

    def _http_error(self, e: urllib.error.HTTPError, latency: int) -> ProviderError:
        status = e.code
        try:
            payload = json.loads(e.read(20_000).decode("utf-8", "replace"))
        except Exception:
            payload = None
        err = payload.get("error") if isinstance(payload, dict) else None
        message = err.get("message") if isinstance(err, dict) else (err if isinstance(err, str) else None)
        message = _short(redact(str(message or e.reason or f"HTTP {status}"), self._key))
        etype = err.get("type") if isinstance(err, dict) else None
        ecode = err.get("code") if isinstance(err, dict) else None
        retry_after = None
        ra = e.headers.get("Retry-After") if e.headers else None
        if ra and ra.strip().isdigit():
            retry_after = int(ra.strip())
        if status in (401, 403) or etype == "authentication_error":
            return ProviderError("ai_auth_failed", f"The AI provider refused the API key ({message})", http_status=status)
        if status == 404 and (ecode == "model_not_found" or "model" in message.lower()):
            return ProviderError("ai_model_not_found", f"The AI provider does not know this model ({message})", http_status=status)
        if status == 429:
            return ProviderError("ai_rate_limited", f"The AI provider is busy or out of free quota ({message})", http_status=status, retry_after=retry_after)
        if status in (400, 404, 413, 422):
            return ProviderError("ai_bad_request", f"The AI provider rejected the request ({message})", http_status=status)
        return ProviderError("ai_provider_error", f"The AI provider failed ({message})", http_status=status, retry_after=retry_after)

    @property
    def public_url(self) -> str:
        """Address without credentials or query, safe to show and log."""
        p = urllib.parse.urlsplit(self.base_url)
        host = p.hostname or ""
        port = f":{p.port}" if p.port else ""
        return f"{p.scheme}://{host}{port}{p.path}"

    # --- API ----------------------------------------------------------------------------------

    def chat(self, *, model: str, messages: list[dict[str, str]], max_tokens: int, temperature: float | None,
             json_mode: bool, timeout: float) -> ProviderReply:
        body: dict[str, Any] = {"model": model, "messages": messages, "max_tokens": max_tokens, "stream": False}
        if temperature is not None:
            body["temperature"] = temperature
        if json_mode:
            body["response_format"] = {"type": "json_object"}
        status, data, latency = self._request("POST", "/chat/completions", body, timeout)
        try:
            choice = data["choices"][0]
            content = choice["message"].get("content")
        except (KeyError, IndexError, TypeError, AttributeError):
            raise ProviderError("ai_bad_response", "The AI provider's answer has no message", http_status=status) from None
        if isinstance(content, list):  # some servers return content parts
            content = "".join(p.get("text", "") for p in content if isinstance(p, dict))
        if not isinstance(content, str) or not content.strip():
            raise ProviderError("ai_empty_response", "The AI provider answered with an empty message", http_status=status)
        usage = None
        u = data.get("usage") if isinstance(data, dict) else None
        if isinstance(u, dict):
            def num(k: str) -> int | None:
                v = u.get(k)
                return int(v) if isinstance(v, (int, float)) and v >= 0 else None
            usage = Usage(num("prompt_tokens"), num("completion_tokens"), num("total_tokens"))
            if usage.total_tokens is None and usage.prompt_tokens is not None and usage.completion_tokens is not None:
                usage.total_tokens = usage.prompt_tokens + usage.completion_tokens
        return ProviderReply(
            text=content, model=data.get("model") if isinstance(data.get("model"), str) else None, usage=usage,
            http_status=status, latency_ms=latency, raw_finish_reason=choice.get("finish_reason"),
        )

    def list_models(self, *, timeout: float) -> list[dict[str, Any]]:
        # FreeLLMAPI lists its whole catalog unless asked for the models it can serve right now.
        path = "/models?available=true" if self.name == "freellmapi" else "/models"
        _, data, _ = self._request("GET", path, None, timeout)
        rows = data.get("data") if isinstance(data, dict) else None
        if not isinstance(rows, list):
            raise ProviderError("ai_bad_response", "The AI provider's model list is not in the expected format")
        out = []
        for m in rows:
            if isinstance(m, dict) and isinstance(m.get("id"), str):
                out.append({"id": m["id"], "owned_by": m.get("owned_by") if isinstance(m.get("owned_by"), str) else None})
        return out


UNIFIED_KEY_LENGTH = len("freellmapi-") + 48  # FreeLLMAPI: "freellmapi-" + 24 random bytes in hex


def key_kind(provider: str, key: str) -> str:
    """What kind of key is set, without revealing it: none / unified / licence / spaces / short / other / custom.

    Only the public prefix and the length are looked at (FreeLLMAPI keys: "freellmapi-" + 48 hex
    characters; "fla_..." is its Premium licence key, which is not an API key).
    """
    if not key:
        return "none"
    if provider != "freellmapi":
        return "custom"
    if key != key.strip() or any(c.isspace() for c in key) or key[:1] in "\"'" or key[-1:] in "\"'":
        return "spaces"
    if key.lower().startswith("fla_"):
        return "licence"
    if key.startswith("freellmapi-"):
        return "unified" if len(key) == UNIFIED_KEY_LENGTH else "short"
    return "other"


def build_provider(settings) -> OpenAICompatibleProvider:
    if settings.ai_provider == "none":
        raise ProviderError("ai_not_configured", "No AI provider is configured (AI_PROVIDER=none)")
    return OpenAICompatibleProvider(settings.ai_provider, settings.ai_base_url_effective, settings.ai_api_key.get_secret_value())
