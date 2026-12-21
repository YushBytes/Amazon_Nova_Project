"""The one client for the local Ollama runtime (ADR 0021).

Frame analysis (`analysis_provider.OllamaProvider`) and agent planning
(`agent_planner`) both talk to Ollama through `chat()` here, so timeouts,
error classification and model identity are decided once.

* Standard library HTTP only: no SDK, no new dependency.
* Every request has a finite timeout (`LOCAL_MODEL_TIMEOUT_SECONDS`).
* The URL is validated by `config.load_ollama_url` (private network only
  unless explicitly overridden), so local mode cannot leak data by a typo.
* Model identity is `name@<12 hex of the digest>` read from the runtime, so a
  stored result names the exact weights that produced it, not only a tag
  that can be re-pulled to different bytes.
* Request and response bodies are never logged: they hold frames, documents
  and model output.
"""

from __future__ import annotations

import json
import logging
import threading
import time
import urllib.error
import urllib.request

import config

logger = logging.getLogger(__name__)


class LocalModelError(Exception):
    """A failed local-model call, with a stable code and retry class."""

    def __init__(self, code: str, retryable: bool = False):
        super().__init__(code)
        self.code = code
        self.retryable = retryable


_identity_lock = threading.Lock()
_identities: dict[tuple[str, str], tuple[float, str]] = {}
_IDENTITY_TTL = 300.0


def _request(path: str, body: dict | None = None, *, timeout: float) -> dict:
    url = config.load_ollama_url() + path
    data = None if body is None else json.dumps(body).encode()
    request = urllib.request.Request(
        url, data=data, method="POST" if data is not None else "GET",
        headers={"Content-Type": "application/json"},
    )
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:  # noqa: S310 - URL validated by config
            return json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        # 404: model not pulled (permanent until an operator pulls it);
        # 5xx: runtime trouble, possibly out of memory (worth one more try).
        code = "MODEL_NOT_FOUND" if exc.code == 404 else f"OLLAMA_HTTP_{exc.code}"
        raise LocalModelError(code, retryable=exc.code >= 500) from None
    except TimeoutError:
        raise LocalModelError("LOCAL_MODEL_TIMEOUT", retryable=True) from None
    except urllib.error.URLError as exc:
        if isinstance(exc.reason, TimeoutError):
            raise LocalModelError("LOCAL_MODEL_TIMEOUT", retryable=True) from None
        raise LocalModelError("OLLAMA_UNREACHABLE", retryable=True) from None
    except (OSError, ValueError):
        raise LocalModelError("OLLAMA_BAD_RESPONSE", retryable=True) from None


def model_identity(model: str, *, timeout: float = 5.0) -> str:
    """`name@digest12` for a pulled model; raises MODEL_NOT_FOUND otherwise."""
    key = (config.load_ollama_url(), model)
    now = time.monotonic()
    with _identity_lock:
        cached = _identities.get(key)
        if cached and now - cached[0] < _IDENTITY_TTL:
            return cached[1]
    tags = _request("/api/tags", timeout=timeout)
    wanted = model if ":" in model else model + ":latest"
    for entry in tags.get("models") or []:
        if entry.get("name") in {model, wanted} or entry.get("model") in {model, wanted}:
            identity = f"{model}@{str(entry.get('digest') or '')[:12]}"
            with _identity_lock:
                _identities[key] = (now, identity)
            return identity
    raise LocalModelError("MODEL_NOT_FOUND")


def reset() -> None:
    with _identity_lock:
        _identities.clear()


def chat(messages: list[dict], *, model: str, format: dict | str | None = None,
         tools: list[dict] | None = None, max_tokens: int = 1000,
         timeout: float | None = None, num_ctx: int = 8192) -> dict:
    """One non-streaming chat call with greedy decoding and thinking off.

    Thinking is off because the reasoning trace is not shown to anyone and
    it multiplies CPU time; structured output is constrained by `format`
    (a JSON schema) and still validated by the caller.
    """
    body: dict = {
        "model": model,
        "messages": messages,
        "stream": False,
        "think": False,
        "options": {"temperature": 0, "num_predict": int(max_tokens), "num_ctx": int(num_ctx)},
        # Unload after this idle period (ADR 0028): a resident 3+ GB model must
        # not crowd out image generation, FFmpeg or the rest of the host.
        "keep_alive": config.load_local_model_keep_alive(),
    }
    if format is not None:
        body["format"] = format
    if tools:
        body["tools"] = tools
    started = time.monotonic()
    response = _request("/api/chat", body,
                        timeout=timeout or config.load_local_model_timeout_seconds())
    logger.info("local model %s answered in %.1fs (%s prompt / %s output tokens)",
                model, time.monotonic() - started,
                response.get("prompt_eval_count"), response.get("eval_count"))
    if not isinstance(response.get("message"), dict):
        raise LocalModelError("OLLAMA_BAD_RESPONSE")
    used = int(response.get("prompt_eval_count") or 0) + int(response.get("eval_count") or 0)
    if used >= int(num_ctx):
        # Ollama drops the START of an over-long prompt (the instructions),
        # so a full window is never trusted as a complete answer.
        response["done_reason"] = "length"
    return response


def unload(model: str, *, timeout: float = 10.0) -> None:
    """Ask the runtime to free a model's memory now (keep_alive 0)."""
    try:
        _request("/api/generate", {"model": model, "keep_alive": 0}, timeout=timeout)
    except LocalModelError:
        pass


def status(*, timeout: float = 3.0) -> dict:
    """Runtime reachability and whether each configured model is pulled.

    Names and digests only - safe to show to a signed-in user."""
    wanted = {"vision": config.load_local_vision_model(), "planner": config.load_local_llm_model()}
    try:
        version = _request("/api/version", timeout=timeout).get("version")
    except LocalModelError as exc:
        return {"reachable": False, "error": exc.code, "version": None,
                "models": {role: {"name": name, "available": False, "identity": None}
                           for role, name in wanted.items()}}
    models = {}
    for role, name in wanted.items():
        try:
            models[role] = {"name": name, "available": True,
                            "identity": model_identity(name, timeout=timeout)}
        except LocalModelError:
            models[role] = {"name": name, "available": False, "identity": None}
    return {"reachable": True, "error": None, "version": version, "models": models}


__all__ = ("LocalModelError", "chat", "model_identity", "reset", "status", "unload")
