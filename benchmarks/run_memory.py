"""Compara estrategias de memoria (buffer / summary / vector) en conversaciones con seguimientos.

Métricas: tokens de prompt acumulados, latencia total y cobertura de conceptos en cada respuesta
(las preguntas de seguimiento solo se pueden responder bien usando la memoria).

Uso: python -m benchmarks.run_memory [modelo]
"""

import asyncio
import statistics
import sys
from datetime import date

from benchmarks.common import RESULTS, keyword_score, load_eval, make_service

STRATEGIES = ["buffer", "summary", "vector"]


async def run(strategy: str, model: str | None, convs: list[dict]) -> dict:
    service, _ = make_service(model=model, memory=strategy)
    ptok = ctok = 0
    lat = 0.0
    scores: list[float] = []
    followups: list[float] = []
    for c in convs:
        sid = f"mem-{strategy}-{c['name']}"
        for i, t in enumerate(c["turns"]):
            r = await service.chat(sid, t["q"])
            ptok += r.prompt_tokens
            ctok += r.completion_tokens
            lat += r.latency_ms
            s = keyword_score(r.answer, t["any_groups"])
            scores.append(s)
            if i > 0:
                followups.append(s)
    return {"strategy": strategy, "ptok": ptok, "ctok": ctok, "lat_s": lat / 1000,
            "quality": statistics.mean(scores), "followup": statistics.mean(followups)}


async def main(model: str | None) -> None:
    convs = load_eval()["conversations"]
    res = []
    for s in STRATEGIES:
        print(f"== {s}", flush=True)
        res.append(await run(s, model, convs))
    lines = [f"# Benchmark de estrategias de memoria ({date.today()})", "",
             f"Modelo: `{model or 'por defecto'}` · {sum(len(c['turns']) for c in convs)} turnos en {len(convs)} conversaciones.", "",
             "| Estrategia | Tokens prompt (total) | Tokens salida | Latencia total (s) | Calidad global | Calidad en seguimientos |",
             "|---|---|---|---|---|---|"]
    for r in res:
        lines.append(f"| {r['strategy']} | {r['ptok']} | {r['ctok']} | {r['lat_s']:.1f} | {r['quality']:.2f} | {r['followup']:.2f} |")
    out = RESULTS / "memory.md"
    out.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"Escrito {out}")


if __name__ == "__main__":
    asyncio.run(main(sys.argv[1] if len(sys.argv) > 1 else None))
