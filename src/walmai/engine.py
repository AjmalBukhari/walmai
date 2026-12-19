"""Native WalmAI inference engine (OpenAI-compatible HTTP).

This keeps WalmAI independent: no external brain framework required. It talks to
any OpenAI-compatible endpoint (llama.cpp, Ollama, vLLM, LM Studio, or cloud
providers) using the user's configured base URL / API key / model.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Any, Iterator

import httpx


DEFAULT_BASE_URLS = {
    "ollama": "http://127.0.0.1:11434/v1",
    "llamacpp": "http://127.0.0.1:8080/v1",
    "vllm": "http://127.0.0.1:8001/v1",
    "lmstudio": "http://127.0.0.1:1234/v1",
    "openai": "https://api.openai.com/v1",
    "openrouter": "https://openrouter.ai/api/v1",
}


@dataclass
class GenerationResult:
    content: str
    raw: dict[str, Any] | None = None


class WalmAIEngine:
    def __init__(self, provider: str, base_url: str, api_key: str = "", model: str = ""):
        self.provider = provider or "custom"
        self.base_url = base_url.rstrip("/")
        self.api_key = api_key or ""
        self.model = model or ""
        self._gpu_monitor = None
        self._energy_monitor = None

    def _headers(self) -> dict[str, str]:
        headers = {"Content-Type": "application/json"}
        if self.api_key:
            headers["Authorization"] = f"Bearer {self.api_key}"
        return headers

    def list_models(self) -> list[str]:
        try:
            with httpx.Client(timeout=10) as client:
                r = client.get(f"{self.base_url}/models", headers=self._headers())
                r.raise_for_status()
                data = r.json()
            items = data.get("data", []) if isinstance(data, dict) else []
            out = []
            for item in items:
                if isinstance(item, dict) and item.get("id"):
                    out.append(str(item["id"]))
                elif isinstance(item, str):
                    out.append(item)
            return out
        except Exception:
            return [self.model] if self.model else []

    def health_check(self) -> bool:
        try:
            models = self.list_models()
            if models:
                return True
            # Some servers don't expose /models but do accept chat; probe lightly.
            with httpx.Client(timeout=5) as client:
                r = client.get(self.base_url, headers=self._headers())
            return r.status_code < 500
        except Exception:
            return False

    def generate(
        self,
        messages: list[Any],
        model: str = "",
        temperature: float = 0.7,
        max_tokens: int = 2048,
        **_: Any,
    ) -> GenerationResult:
        payload = {
            "model": model or self.model,
            "messages": _normalize_messages(messages),
            "temperature": temperature,
            "max_tokens": max_tokens,
            "stream": False,
        }
        with httpx.Client(timeout=120) as client:
            r = client.post(f"{self.base_url}/chat/completions", headers=self._headers(), json=payload)
            r.raise_for_status()
            data = r.json()
        content = ""
        try:
            content = data["choices"][0]["message"]["content"] or ""
        except Exception:
            content = json.dumps(data, ensure_ascii=False)
        return GenerationResult(content=content, raw=data)

    def stream_chat(
        self,
        messages: list[Any],
        model: str = "",
        temperature: float = 0.7,
        max_tokens: int = 2048,
        **_: Any,
    ) -> Iterator[dict[str, Any]]:
        payload = {
            "model": model or self.model,
            "messages": _normalize_messages(messages),
            "temperature": temperature,
            "max_tokens": max_tokens,
            "stream": True,
        }
        with httpx.Client(timeout=None) as client:
            with client.stream(
                "POST",
                f"{self.base_url}/chat/completions",
                headers=self._headers(),
                json=payload,
            ) as r:
                r.raise_for_status()
                for line in r.iter_lines():
                    if not line:
                        continue
                    if isinstance(line, bytes):
                        line = line.decode("utf-8", errors="ignore")
                    if not line.startswith("data:"):
                        continue
                    data = line[5:].strip()
                    if not data or data == "[DONE]":
                        break
                    try:
                        yield json.loads(data)
                    except Exception:
                        continue


def _normalize_messages(messages: list[Any]) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for m in messages:
        if isinstance(m, dict):
            role = m.get("role", "user")
            content = m.get("content", "")
        else:
            role = getattr(m, "role", "user")
            content = getattr(m, "content", "")
            role = getattr(role, "value", role)
        if isinstance(content, list):
            # keep OpenAI-style multimodal content as-is
            pass
        else:
            content = "" if content is None else str(content)
        out.append({"role": str(role), "content": content})
    return out
