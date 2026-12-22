"""Helpers compartidos por los benchmarks: scoring por palabras clave y armado del servicio."""

import json
import re
import unicodedata
from pathlib import Path

from agents_mentor.api.main import build_service
from agents_mentor.config import Settings, get_settings
from agents_mentor.llm.clients import build_llm
from agents_mentor.retrieval.retriever import Retriever  # noqa: F401  (re-export para scripts)
from agents_mentor.services.chat import NO_CONTEXT_ANSWER

HERE = Path(__file__).parent
RESULTS = HERE / "results"
RESULTS.mkdir(exist_ok=True)


def load_eval() -> dict:
    return json.loads((HERE / "eval_set.json").read_text(encoding="utf-8"))


def _norm(t: str) -> str:
    t = unicodedata.normalize("NFKD", t.lower())
    return re.sub(r"\s+", " ", "".join(c for c in t if not unicodedata.combining(c)))


def keyword_score(answer: str, any_groups: list[list[str]]) -> float:
    """Fracción de grupos cubiertos: un grupo se cumple si aparece alguna de sus variantes."""
    a = _norm(answer)
    hits = sum(any(_norm(k) in a for k in g) for g in any_groups)
    return hits / len(any_groups)


def is_refusal(answer: str) -> bool:
    a = _norm(answer)
    return answer == NO_CONTEXT_ANSWER or "no encontr" in a or "no tengo informacion" in a or "no se menciona" in a


def make_service(model: str | None = None, memory: str | None = None):
    base = get_settings()
    upd = {}
    if memory:
        upd["memory_strategy"] = memory
    s: Settings = base.model_copy(update=upd)
    llm = build_llm(s, model)
    return build_service(s, llm=llm), s
