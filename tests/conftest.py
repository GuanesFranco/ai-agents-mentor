"""Dobles de prueba determinísticos: LLM falso y embedder basado en bolsa de palabras hash."""

import hashlib
import re

import chromadb
import pytest

from agents_mentor.domain.models import LLMResult, Message


class FakeEmbedder:
    DIM = 2048

    def embed(self, texts):
        out = []
        for t in texts:
            v = [0.0] * self.DIM
            for w in re.findall(r"\w+", t.lower()):
                v[int(hashlib.md5(w.encode()).hexdigest(), 16) % self.DIM] += 1.0  # noqa: S324
            n = sum(x * x for x in v) ** 0.5 or 1.0
            out.append([x / n for x in v])
        return out


class FakeLLM:
    model = "fake-llm"

    def __init__(self, reply="Respuesta simulada"):
        self.reply = reply
        self.calls: list[list[Message]] = []

    async def chat(self, messages, *, max_tokens=None):
        self.calls.append(messages)
        return LLMResult(text=self.reply, model=self.model, prompt_tokens=10, completion_tokens=5, latency_ms=1.0)


@pytest.fixture
def embedder():
    return FakeEmbedder()


@pytest.fixture
def fake_llm():
    return FakeLLM()


@pytest.fixture
def chroma_client():
    return chromadb.EphemeralClient()
