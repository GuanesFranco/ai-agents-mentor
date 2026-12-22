"""Embeddings locales (ONNX, sin torch) y acceso a ChromaDB."""

import os
import shutil
import tempfile
from pathlib import Path
from typing import Protocol

import chromadb
from fastembed import TextEmbedding

from agents_mentor.config import Settings


class Embedder(Protocol):
    def embed(self, texts: list[str]) -> list[list[float]]: ...


class FastEmbedder:
    def __init__(self, model_name: str):
        self._model = TextEmbedding(model_name=model_name)

    def embed(self, texts: list[str]) -> list[list[float]]:
        return [v.tolist() for v in self._model.embed(texts)]


def resolve_chroma_dir(chroma_dir: Path) -> Path:
    """En AWS Lambda (/app solo lectura), copia el índice pre-armado a /tmp en el cold start."""
    if not os.environ.get("AWS_LAMBDA_FUNCTION_NAME"):
        chroma_dir.mkdir(parents=True, exist_ok=True)
        return chroma_dir
    runtime_dir = Path(tempfile.gettempdir()) / "agents_chroma"
    if chroma_dir.exists() and not (runtime_dir / "chroma.sqlite3").exists():
        shutil.copytree(chroma_dir, runtime_dir, dirs_exist_ok=True)
    else:
        runtime_dir.mkdir(parents=True, exist_ok=True)
    return runtime_dir


def get_client(settings: Settings) -> chromadb.ClientAPI:
    path = resolve_chroma_dir(settings.chroma_dir)
    return chromadb.PersistentClient(path=str(path))


def get_docs_collection(client: chromadb.ClientAPI):
    return client.get_or_create_collection("agent_docs", metadata={"hnsw:space": "cosine"})
