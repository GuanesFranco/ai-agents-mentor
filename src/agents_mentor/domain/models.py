"""Modelos tipados del dominio (fronteras de la API y del pipeline)."""

from typing import Literal

from pydantic import BaseModel, Field

Role = Literal["user", "assistant", "system"]
MemoryStrategy = Literal["buffer", "summary", "vector"]


class Message(BaseModel):
    role: Role
    content: str


class Chunk(BaseModel):
    id: str
    text: str
    source: str
    page: int


class RetrievedChunk(BaseModel):
    chunk: Chunk
    score: float = Field(ge=0, le=1, description="Similitud coseno normalizada")


class LLMResult(BaseModel):
    text: str
    model: str
    prompt_tokens: int = 0
    completion_tokens: int = 0
    latency_ms: float = 0.0


class ChatRequest(BaseModel):
    session_id: str = Field(min_length=1, max_length=64, pattern=r"^[\w\-]+$")
    message: str = Field(min_length=1, max_length=2000)
    memory_strategy: MemoryStrategy | None = None


class Source(BaseModel):
    document: str
    page: int
    score: float


class ChatResponse(BaseModel):
    session_id: str
    answer: str
    sources: list[Source] = []
    model: str
    memory_strategy: MemoryStrategy
    prompt_tokens: int
    completion_tokens: int
    latency_ms: float


class SessionInfo(BaseModel):
    session_id: str
    memory_strategy: MemoryStrategy
    turns: int
