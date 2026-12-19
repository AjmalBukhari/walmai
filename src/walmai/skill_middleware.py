"""Per-query skill auto-injection middleware (v0.17.x).

Pure-ASGI middleware that appends the most relevant SKILL.md guidance to the
last user message of every ``POST /v1/chat/completions`` request. It is the
safe path to "the assistant always uses the skill library": no agent loop, no
model function-calling, and the streaming response passes through byte-for-byte
(only the request body is touched).

Why the user message and not a system message: OpenJarvis' chat route treats
ANY caller-supplied system message as "the caller owns the prompt" and skips
its ``SystemPromptBuilder`` — which would drop the persona's current-time
section (and any persona files the user adds later). Appending to the last
user message leaves the whole system-prompt pipeline untouched.

Everything here is best-effort: a malformed body, a missing library, or any
error just passes the original request through — chat never breaks because of
skill injection.
"""

from __future__ import annotations

import json
import logging
from typing import Any, Awaitable, Callable

_log = logging.getLogger("walmai.skill_middleware")

CHAT_PATH = "/v1/chat/completions"


async def _read_full_body(receive: Callable[[], Awaitable[dict[str, Any]]]) -> bytes:
    """Buffer the whole request body (handles chunked uploads). Never raises."""
    chunks: list[bytes] = []
    try:
        while True:
            message = await receive()
            if message.get("type") != "http.request":
                break  # disconnect / other — stop with what we have
            body = message.get("body", b"")
            if body:
                chunks.append(body)
            if not message.get("more_body", False):
                break
    except Exception:  # pragma: no cover — best-effort by design
        pass
    return b"".join(chunks)


def _content_to_text(content: Any) -> str:
    """Extract plain text from an OpenAI-style message content (str or parts)."""
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts = [
            str(item.get("text", ""))
            for item in content
            if isinstance(item, dict) and item.get("type") == "text"
        ]
        return "\n".join(parts)
    return ""


def inject_skills_into_body(body: bytes) -> bytes:
    """Return *body* with relevant-skill guidance appended to the last user
    message. The original bytes are returned on ANY problem — this never
    breaks the request."""
    if not body:
        return body
    try:
        data = json.loads(body)
    except Exception:
        return body
    if not isinstance(data, dict):
        return body
    messages = data.get("messages")
    if not isinstance(messages, list) or not messages:
        return body

    user_idx = None
    for i in range(len(messages) - 1, -1, -1):
        m = messages[i]
        if isinstance(m, dict) and m.get("role") == "user":
            user_idx = i
            break
    if user_idx is None:
        return body

    msg = messages[user_idx]
    query = _content_to_text(msg.get("content"))
    if not query.strip():
        return body

    from walmai import automation

    block = automation.relevant_skills_prompt(query)
    if not block:
        return body

    content = msg.get("content")
    if isinstance(content, str):
        msg["content"] = f"{content}\n\n{block}"
    elif isinstance(content, list):
        msg["content"] = [*content, {"type": "text", "text": block}]
    else:
        return body  # unexpected shape — leave the message untouched
    try:
        return json.dumps(data, ensure_ascii=False).encode("utf-8")
    except Exception:  # pragma: no cover
        return body


class SkillInjectionMiddleware:
    """ASGI middleware: auto-inject query-relevant skills into chat requests."""

    def __init__(self, app: Any) -> None:
        self.app = app

    async def __call__(self, scope: dict, receive: Any, send: Any) -> None:
        if (
            scope.get("type") != "http"
            or scope.get("method") != "POST"
            or scope.get("path") != CHAT_PATH
        ):
            await self.app(scope, receive, send)
            return

        body = await _read_full_body(receive)
        try:
            new_body = inject_skills_into_body(body)
        except Exception as exc:  # pragma: no cover — best-effort by design
            _log.debug("skill injection skipped: %s", exc)
            new_body = body

        delivered = False

        async def replay() -> dict[str, Any]:
            nonlocal delivered
            if not delivered:
                delivered = True
                return {"type": "http.request", "body": new_body, "more_body": False}
            # Body already delivered. Delegate to the ORIGINAL receive so
            # http.disconnect events flow through untouched. Returning another
            # (empty) http.request here would break Starlette's disconnect
            # listener during streaming responses — it raises "Unexpected
            # message received: http.request" and aborts the SSE stream after
            # the first chunk. Delegating keeps the receive channel's contract
            # intact: the body once, then disconnect-or-block like any normal
            # ASGI server.
            return await receive()

        # `send` is passed through untouched — the streaming response (SSE)
        # is unaffected; only the request body was modified.
        await self.app(scope, replay, send)
