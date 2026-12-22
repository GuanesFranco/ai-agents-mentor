"""Ingesta determinística: PDF -> texto limpio -> chunks con solapamiento -> embeddings -> Chroma."""

import hashlib
import logging
import re
from pathlib import Path

import pymupdf

from agents_mentor.config import Settings
from agents_mentor.domain.models import Chunk
from agents_mentor.storage.vectorstore import Embedder, get_client, get_docs_collection

log = logging.getLogger(__name__)

_SENT_SPLIT = re.compile(r"(?<=[.!?:;])\s+|\n{2,}")


def clean_text(text: str) -> str:
    text = text.replace("\u00ad", "").replace("\u00a0", " ")
    text = re.sub(r"\.{4,}", " ", text)  # puntos de relleno de índices
    text = re.sub(r"-\n(\w)", r"\1", text)  # palabras cortadas por guion al final de línea
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r"\n(?!\n)", " ", text)  # saltos simples -> espacio; se preservan párrafos
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def split_text(text: str, size: int, overlap: int) -> list[str]:
    """Agrupa oraciones hasta `size` caracteres, con solapamiento de `overlap` caracteres."""
    if overlap >= size:
        raise ValueError("chunk_overlap debe ser menor que chunk_size")
    pieces = [p.strip() for p in _SENT_SPLIT.split(text) if p and p.strip()]
    chunks: list[str] = []
    cur = ""
    for p in pieces:
        while len(p) > size:  # oración enorme: corte duro
            if cur:
                chunks.append(cur)
                cur = ""
            chunks.append(p[:size])
            p = p[size - overlap :]
        if cur and len(cur) + len(p) + 1 > size:
            chunks.append(cur)
            tail = cur[-overlap:] if overlap else ""
            # arrancar en límite de palabra para no cortar a mitad de término
            tail = tail[tail.find(" ") + 1 :] if " " in tail else tail
            cur = f"{tail} {p}".strip()
        else:
            cur = f"{cur} {p}".strip()
    if cur:
        chunks.append(cur)
    return [c for c in chunks if len(c) > 40]


def load_pdf(path: Path) -> list[tuple[int, str]]:
    with pymupdf.open(path) as doc:
        return [(i + 1, clean_text(page.get_text())) for i, page in enumerate(doc)]


def build_chunks(path: Path, size: int, overlap: int) -> list[Chunk]:
    chunks: list[Chunk] = []
    for page, text in load_pdf(path):
        for j, piece in enumerate(split_text(text, size, overlap)):
            cid = hashlib.sha1(f"{path.name}|{page}|{j}|{piece}".encode(), usedforsecurity=False).hexdigest()[:16]
            chunks.append(Chunk(id=cid, text=piece, source=path.stem, page=page))
    return chunks


def ingest(settings: Settings, embedder: Embedder, reset: bool = True) -> int:
    """Indexa todos los PDF de docs_dir. Idempotente: ids determinísticos + reset opcional."""
    client = get_client(settings)
    if reset:
        try:
            client.delete_collection("agent_docs")
        except Exception:  # la colección puede no existir todavía
            log.debug("colección inexistente, se crea nueva")
    col = get_docs_collection(client)
    total = 0
    for pdf in sorted(settings.docs_dir.glob("*.pdf")):
        try:
            chunks = build_chunks(pdf, settings.chunk_size, settings.chunk_overlap)
        except Exception as e:  # aislar fallos por documento
            log.error("No se pudo procesar %s: %s", pdf.name, type(e).__name__)
            continue
        for i in range(0, len(chunks), 64):
            batch = chunks[i : i + 64]
            col.upsert(
                ids=[c.id for c in batch],
                documents=[c.text for c in batch],
                embeddings=embedder.embed([c.text for c in batch]),
                metadatas=[{"source": c.source, "page": c.page} for c in batch],
            )
        log.info("%s: %d chunks", pdf.name, len(chunks))
        total += len(chunks)
    return total
