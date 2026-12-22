"""Clientes LLM open source, inyectables y mockeables.

Dos backends: Ollama (local) y cualquier API compatible con OpenAI que sirva modelos
open source (Groq, HF Inference, OpenRouter). Ninguno mantiene memoria: la API envía
el historial completo en cada llamada.
"""

import asyncio
import logging
import random
import time
from typing import Protocol

import httpx

from agents_mentor.config import Settings
from agents_mentor.domain.models import LLMResult, Message

log = logging.getLogger(__name__)


def estimate_tokens(text: str) -> int:
    """Estimación barata (~4 caracteres por token) para comparar estrategias de memoria."""
    return max(1, len(text) // 4)


class LLMError(RuntimeError):
    pass


class LLMClient(Protocol):
    model: str

    async def chat(self, messages: list[Message], *, max_tokens: int | None = None) -> LLMResult: ...


class _BaseClient:
    def __init__(self, settings: Settings, http: httpx.AsyncClient | None = None):
        self.s = settings
        self.model = settings.llm_model
        self._http = http or httpx.AsyncClient(timeout=settings.llm_timeout_s)

    async def _post_with_retry(self, url: str, payload: dict, headers: dict | None = None) -> dict:
        last: Exception | None = None
        for attempt in range(self.s.llm_max_retries + 1):
            try:
                r = await self._http.post(url, json=payload, headers=headers)
                if r.status_code == 429 or r.status_code >= 500:
                    raise httpx.HTTPStatusError("retryable", request=r.request, response=r)
                r.raise_for_status()
                return r.json()
            except (httpx.TransportError, httpx.HTTPStatusError) as e:
                last = e
                retryable = isinstance(e, httpx.TransportError) or e.response.status_code in (429, 500, 502, 503, 504)
                if not retryable or attempt == self.s.llm_max_retries:
                    break
                delay = min(2**attempt, 20) + random.random()
                if isinstance(e, httpx.HTTPStatusError) and e.response.status_code == 429:
                    ra = e.response.headers.get("retry-after")
                    if ra:
                        try:
                            delay = min(max(delay, float(ra) + 0.25), 15.0)
                        except ValueError:
                            pass
                log.warning("LLM error (%s), reintento %d en %.1fs", type(e).__name__, attempt + 1, delay)
                await asyncio.sleep(delay)
        raise LLMError(f"Fallo al invocar el LLM: {type(last).__name__}") from last

    @staticmethod
    def _dump(messages: list[Message]) -> list[dict]:
        return [m.model_dump() for m in messages]


class OllamaClient(_BaseClient):
    async def chat(self, messages: list[Message], *, max_tokens: int | None = None) -> LLMResult:
        payload = {
            "model": self.model,
            "messages": self._dump(messages),
            "stream": False,
            "options": {
                "temperature": self.s.llm_temperature,
                "num_predict": max_tokens or self.s.llm_max_tokens,
                "num_ctx": 4096,
            },
        }
        t0 = time.perf_counter()
        data = await self._post_with_retry(f"{self.s.ollama_base_url}/api/chat", payload)
        return LLMResult(
            text=data["message"]["content"].strip(),
            model=self.model,
            prompt_tokens=data.get("prompt_eval_count") or sum(estimate_tokens(m.content) for m in messages),
            completion_tokens=data.get("eval_count") or estimate_tokens(data["message"]["content"]),
            latency_ms=(time.perf_counter() - t0) * 1000,
        )


class OpenAICompatClient(_BaseClient):
    async def chat(self, messages: list[Message], *, max_tokens: int | None = None) -> LLMResult:
        key = self.s.openai_compat_api_key.get_secret_value()
        if not key:
            raise LLMError("Falta OPENAI_COMPAT_API_KEY para el proveedor openai_compat")
        payload = {
            "model": self.model,
            "messages": self._dump(messages),
            "temperature": self.s.llm_temperature,
            "max_tokens": max_tokens or self.s.llm_max_tokens,
        }
        t0 = time.perf_counter()
        data = await self._post_with_retry(
            f"{self.s.openai_compat_base_url}/chat/completions",
            payload,
            {"Authorization": f"Bearer {key}"},
        )
        text = (data["choices"][0]["message"].get("content") or "").strip()
        usage = data.get("usage") or {}
        return LLMResult(
            text=text,
            model=self.model,
            prompt_tokens=usage.get("prompt_tokens") or sum(estimate_tokens(m.content) for m in messages),
            completion_tokens=usage.get("completion_tokens") or estimate_tokens(text),
            latency_ms=(time.perf_counter() - t0) * 1000,
        )


def build_llm(settings: Settings, model: str | None = None) -> LLMClient:
    s = settings.model_copy(update={"llm_model": model}) if model else settings
    return OllamaClient(s) if s.llm_provider == "ollama" else OpenAICompatClient(s)
