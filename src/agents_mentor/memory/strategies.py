"""Estrategias de memoria conversacional implementadas desde cero (sin librerías con memoria).

- BufferMemory:  últimos N turnos literales.
- SummaryMemory: resumen incremental (vía LLM) de los turnos viejos + últimos turnos literales.
- VectorMemory:  todos los turnos se indexan; se recuperan los más similares a la consulta
                 actual (+ el último turno para continuidad).
Cada una expone `context(query)`, `add_turn(user, assistant)`, `turn_count()` y `clear()`.
"""

import inspect
import logging
import uuid
from typing import Protocol

import chromadb

from agents_mentor.domain.models import Message
from agents_mentor.llm.clients import LLMClient
from agents_mentor.storage.vectorstore import Embedder

log = logging.getLogger(__name__)


def memory_collection_name(session_id: str) -> str:
    return f"mem_{uuid.uuid5(uuid.NAMESPACE_URL, session_id).hex}"


class Memory(Protocol):
    strategy: str

    async def context(self, query: str) -> list[Message]: ...
    async def add_turn(self, user: str, assistant: str) -> None: ...
    def turn_count(self) -> int: ...
    def clear(self) -> None: ...


class BufferMemory:
    strategy = "buffer"

    def __init__(self, max_turns: int = 6):
        self.max_turns = max_turns
        self._turns: list[tuple[str, str]] = []
        self._total_turns = 0

    async def context(self, query: str) -> list[Message]:
        out: list[Message] = []
        for u, a in self._turns[-self.max_turns :]:
            out += [Message(role="user", content=u), Message(role="assistant", content=a)]
        return out

    async def add_turn(self, user: str, assistant: str) -> None:
        self._turns.append((user, assistant))
        self._total_turns += 1

    def turn_count(self) -> int:
        return self._total_turns

    def clear(self) -> None:
        self._turns.clear()
        self._total_turns = 0


SUMMARY_PROMPT = (
    "Resumí en español, en máximo 120 palabras, los hechos y temas relevantes de esta "
    "conversación sobre Ingeniería de Agentes de IA para poder continuarla. Conservá términos técnicos."
)


class SummaryMemory:
    strategy = "summary"

    def __init__(self, llm: LLMClient, keep_turns: int = 2, summarize_every: int = 4):
        self.llm = llm
        self.keep_turns = keep_turns
        self.every = summarize_every
        self.summary = ""
        self._turns: list[tuple[str, str]] = []
        self._total_turns = 0

    async def context(self, query: str) -> list[Message]:
        out: list[Message] = []
        if self.summary:
            out.append(Message(role="system", content=f"Resumen de la conversación previa: {self.summary}"))
        for u, a in self._turns[-self.keep_turns :]:
            out += [Message(role="user", content=u), Message(role="assistant", content=a)]
        return out

    async def add_turn(self, user: str, assistant: str) -> None:
        self._turns.append((user, assistant))
        self._total_turns += 1
        if len(self._turns) >= self.every:
            old, self._turns = self._turns[: -self.keep_turns], self._turns[-self.keep_turns :]
            transcript = "\n".join(f"Usuario: {u}\nAsistente: {a}" for u, a in old)
            prior = f"Resumen previo: {self.summary}\n\n" if self.summary else ""
            res = await self.llm.chat(
                [Message(role="system", content=SUMMARY_PROMPT), Message(role="user", content=prior + transcript)],
                max_tokens=250,
            )
            self.summary = res.text

    def turn_count(self) -> int:
        return self._total_turns

    def clear(self) -> None:
        self.summary = ""
        self._turns.clear()
        self._total_turns = 0


class VectorMemory:
    strategy = "vector"

    def __init__(self, client: chromadb.ClientAPI, embedder: Embedder, session_id: str, k: int = 3):
        self._client = client
        self._col_name = memory_collection_name(session_id)
        self.embedder = embedder
        self.k = k
        self.col = client.get_or_create_collection(self._col_name, metadata={"hnsw:space": "cosine"})
        self._last: tuple[str, str] | None = None
        self._n = self.col.count()

    async def context(self, query: str) -> list[Message]:
        out: list[Message] = []
        if self.col.count():
            res = self.col.query(
                query_embeddings=self.embedder.embed([query]),
                n_results=min(self.k, self.col.count()),
            )
            for doc in res["documents"][0]:
                if self._last and doc == f"{self._last[0]}\n{self._last[1]}":
                    continue
                u, _, a = doc.partition("\n")
                out += [Message(role="user", content=u), Message(role="assistant", content=a)]
        if self._last:
            out += [Message(role="user", content=self._last[0]), Message(role="assistant", content=self._last[1])]
        return out

    async def add_turn(self, user: str, assistant: str) -> None:
        # Se aplana el salto de línea del usuario para poder reconstruir el par (u, a)
        user_flat = user.replace("\n", " ")
        doc = f"{user_flat}\n{assistant}"
        self.col.upsert(ids=[str(self._n)], documents=[doc], embeddings=self.embedder.embed([doc]))
        self._n += 1
        self._last = (user_flat, assistant)

    def turn_count(self) -> int:
        return self.col.count()

    def clear(self) -> None:
        try:
            self._client.delete_collection(self._col_name)
        except Exception:
            log.debug("Colección de memoria %s no existía al limpiar", self._col_name)
        self.col = self._client.get_or_create_collection(self._col_name, metadata={"hnsw:space": "cosine"})
        self._last = None
        self._n = 0


class SessionStore:
    """Memoria por sesión, en proceso y acotada en cantidad (evita crecimiento ilimitado en RAM / /tmp)."""

    def __init__(self, factory, default_strategy: str = "buffer", on_reset=None, max_sessions: int = 256):
        self._factory = factory
        self._arity = len(inspect.signature(factory).parameters)
        self._default_strategy = default_strategy
        self._on_reset = on_reset
        self._max_sessions = max_sessions
        self._sessions: dict[str, Memory] = {}

    def _build(self, session_id: str, strategy: str) -> Memory:
        if self._arity >= 2:
            return self._factory(session_id, strategy)
        return self._factory(session_id)

    def get(self, session_id: str, strategy: str | None = None) -> Memory:
        target = strategy or self._default_strategy
        if session_id in self._sessions:
            current = self._sessions[session_id]
            if strategy is None or current.strategy == strategy:
                return current
            current.clear()
        elif self._max_sessions > 0 and len(self._sessions) >= self._max_sessions:
            oldest = next(iter(self._sessions))
            self.reset(oldest)
        self._sessions[session_id] = self._build(session_id, target)
        return self._sessions[session_id]

    def info(self, session_id: str) -> tuple[str, int]:
        mem = self._sessions.get(session_id)
        if mem is None:
            return (self._default_strategy, 0)
        return (mem.strategy, mem.turn_count())

    def reset(self, session_id: str) -> None:
        mem = self._sessions.pop(session_id, None)
        if mem is not None:
            mem.clear()
        if self._on_reset is not None:
            self._on_reset(session_id)
