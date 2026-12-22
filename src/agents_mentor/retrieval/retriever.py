"""Recuperación híbrida: densa (ChromaDB) + léxica (BM25) con glosario ES->EN, fusionadas.

Los documentos fuente están en inglés y las preguntas suelen ser en español. El embedding
multilingüe cubre lo semántico; BM25 + glosario cubre siglas y términos exactos (MCP, SKILL.md, AGENTS.md, OWASP...).
Todo es determinístico y corre antes de invocar al LLM.
"""

import math
import re
import unicodedata
from collections import Counter

import numpy as np

from agents_mentor.domain.models import Chunk, RetrievedChunk
from agents_mentor.storage.vectorstore import Embedder

STOPWORDS = set(
    "el la los las un una unos unas de del al y o u en a por para con sin que qué como cómo es son ser se su sus lo le "
    "me mi te tu nos hay esta este esto estos estas ese eso cual cuál cuales cuáles porque por qué cuando donde "
    "the a an of to in on for and or is are be it its that this with as by from at what which how why does do "
    "recomendable existe existen significa significan sirve funciona consiste".split()
)

# Glosario mínimo ES -> EN del dominio de Agentes de IA (expansión de consulta determinística)
GLOSSARY = {
    "agente": "agent", "agentes": "agents", "flujo": "workflow", "flujos": "workflows",
    "herramienta": "tool", "herramientas": "tools", "habilidad": "skill", "habilidades": "skills",
    "instruccion": "instruction", "instrucciones": "instructions", "memoria": "memory",
    "contexto": "context", "ventana": "window", "compactacion": "compaction", "resumen": "summary",
    "evaluacion": "eval evaluation", "evaluaciones": "evals evaluations", "prueba": "eval test",
    "pruebas": "evals tests", "calidad": "quality grading", "seguridad": "security guardrails",
    "inyeccion": "injection", "ataque": "attack", "riesgo": "risk", "riesgos": "risks",
    "permisos": "permissions agency", "orquestador": "orchestrator manager",
    "orquestacion": "orchestration", "subagente": "subagent", "subagentes": "subagents",
    "multiagente": "multi-agent", "sesion": "session", "sesiones": "sessions",
    "persistente": "persistent long-running", "largo": "long-running", "plazo": "long-running",
    "progresiva": "progressive disclosure", "divulgacion": "disclosure", "carga": "loading",
    "carpeta": "directory folder", "carpetas": "directories folders", "archivo": "file",
    "archivos": "files", "plantilla": "template", "configurar": "configure setup",
    "configuracion": "configuration setup", "crear": "build create", "diseno": "design",
    "disenar": "design", "patrones": "patterns", "patron": "pattern", "enrutamiento": "routing",
    "encadenamiento": "chaining", "paralelizacion": "parallelization", "bucle": "loop",
    "servidor": "server", "cliente": "client", "recursos": "resources", "protocolo": "protocol",
    "errores": "errors", "fallos": "failures", "arnes": "harness", "entorno": "harness environment",
    "degradacion": "rot degradation", "notas": "notes note-taking", "estado": "state progress",
}

# Siglas y términos clave del dominio de Agentes de IA expandidos también para el embedding multilingüe
ACRONYMS = {
    "mcp": "Model Context Protocol host client server tools resources",
    "skill": "Agent Skills SKILL.md progressive disclosure",
    "skills": "Agent Skills SKILL.md progressive disclosure",
    "agents": "AGENTS.md instructions coding agents",
    "owasp": "OWASP Top 10 LLM prompt injection excessive agency security",
    "eval": "agent evaluations grading benchmarks",
    "evals": "agent evaluations grading benchmarks",
    "hitl": "human in the loop approval guardrails",
    "rag": "retrieval augmented generation context",
    "llm": "large language model augmented",
}


def expand_acronyms(query: str) -> str:
    tokens = set(re.findall(r"[a-z0-9]+", normalize(query)))
    extra = [desc for acr, desc in ACRONYMS.items() if acr in tokens]
    return f"{query} ({', '.join(extra)})" if extra else query


def normalize(text: str) -> str:
    text = unicodedata.normalize("NFKD", text.lower())
    return "".join(c for c in text if not unicodedata.combining(c))


def tokenize(text: str, expand: bool = False) -> list[str]:
    stop = {normalize(w) for w in STOPWORDS}
    toks = [t for t in re.findall(r"[a-z0-9]+", normalize(text)) if t not in stop and len(t) > 1]
    if not expand:
        return toks
    out = list(toks)
    for t in toks:
        if t in GLOSSARY:
            out += re.findall(r"[a-z0-9]+", GLOSSARY[t])
    return out


class BM25:
    def __init__(self, docs: list[list[str]], k1: float = 1.5, b: float = 0.75):
        self.k1, self.b = k1, b
        self.tf = [Counter(d) for d in docs]
        self.len = [len(d) for d in docs]
        self.avg = (sum(self.len) / len(docs)) if docs else 0.0
        df: Counter = Counter()
        for d in self.tf:
            df.update(d.keys())
        n = len(docs)
        self.idf = {t: math.log(1 + (n - f + 0.5) / (f + 0.5)) for t, f in df.items()}

    def scores(self, query: list[str]) -> np.ndarray:
        s = np.zeros(len(self.tf))
        for t in set(query):
            if t not in self.idf:
                continue
            for i, tf in enumerate(self.tf):
                f = tf.get(t, 0)
                if f:
                    norm = self.k1 * (1 - self.b + self.b * self.len[i] / self.avg)
                    s[i] += self.idf[t] * f * (self.k1 + 1) / (f + norm)
        return s


class Retriever:
    def __init__(self, collection, embedder: Embedder, top_k: int, min_relevance: float, lexical_weight: float = 0.3):
        self.col = collection
        self.embedder = embedder
        self.top_k = top_k
        self.min_relevance = min_relevance
        self.lw = lexical_weight
        self._built_for = -1
        self._ids: list[str] = []
        self._docs: list[str] = []
        self._metas: list[dict] = []
        self._emb = np.zeros((0, 0))
        self._bm25: BM25 | None = None

    def _ensure_index(self) -> None:
        n = self.col.count()
        if n == self._built_for:
            return
        data = self.col.get(include=["documents", "metadatas", "embeddings"])
        self._ids, self._docs, self._metas = data["ids"], data["documents"], data["metadatas"]
        emb = np.asarray(data["embeddings"], dtype=float)
        norms = np.linalg.norm(emb, axis=1, keepdims=True)
        self._emb = emb / np.where(norms == 0, 1, norms)
        self._bm25 = BM25([tokenize(d) for d in self._docs])
        self._built_for = n

    def search(self, query: str) -> list[RetrievedChunk]:
        if self.col.count() == 0:
            return []
        self._ensure_index()
        expanded = expand_acronyms(query)
        q = np.asarray(self.embedder.embed([expanded])[0], dtype=float)
        q = q / (np.linalg.norm(q) or 1.0)
        vec = np.clip(self._emb @ q, 0.0, 1.0)
        lex = self._bm25.scores(tokenize(expanded, expand=True))
        lex_norm = lex / lex.max() if lex.max() > 0 else lex
        # Un match léxico solo suma si hay algo de similitud semántica (evita ruido en consultas off-topic)
        fused = (1 - self.lw) * vec + self.lw * lex_norm * np.minimum(1.0, vec / 0.35)
        out: list[RetrievedChunk] = []
        for i in np.argsort(-fused)[: self.top_k]:
            if fused[i] < self.min_relevance:
                continue
            m = self._metas[i]
            out.append(
                RetrievedChunk(
                    chunk=Chunk(id=self._ids[i], text=self._docs[i], source=m["source"], page=m["page"]),
                    score=float(min(1.0, fused[i])),
                )
            )
        return out
