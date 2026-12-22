"""Benchmark de modelos open source: calidad (cobertura de conceptos), rechazo off-topic, latencia y tokens.

Uso: python -m benchmarks.run_models llama3.2 qwen2.5:3b gemma2:2b
"""

import asyncio
import statistics
import sys
from datetime import date

from benchmarks.common import RESULTS, is_refusal, keyword_score, load_eval, make_service


async def bench(model: str, qs: list[dict]) -> dict:
    service, _ = make_service(model=model)
    rows = []
    for i, item in enumerate(qs):
        r = await service.chat(f"bench-{model.replace(':', '_').replace('.', '_')}-{i}", item["q"])
        if item.get("off_topic"):
            rows.append({"q": item["q"], "score": 1.0 if is_refusal(r.answer) else 0.0, "off": True, "r": r})
        else:
            rows.append({"q": item["q"], "score": keyword_score(r.answer, item["any_groups"]), "off": False, "r": r})
    on = [x for x in rows if not x["off"]]
    llm_rows = [x for x in rows if x["r"].latency_ms > 0]
    return {
        "model": model,
        "quality": statistics.mean(x["score"] for x in on),
        "offtopic_ok": all(x["score"] == 1.0 for x in rows if x["off"]),
        "latency_s": statistics.mean(x["r"].latency_ms for x in llm_rows) / 1000 if llm_rows else 0,
        "ptok": statistics.mean(x["r"].prompt_tokens for x in llm_rows) if llm_rows else 0,
        "ctok": statistics.mean(x["r"].completion_tokens for x in llm_rows) if llm_rows else 0,
        "rows": rows,
    }


async def main(models: list[str]) -> None:
    qs = load_eval()["questions"]
    results = []
    for m in models:
        print(f"== {m}", flush=True)
        try:
            results.append(await bench(m, qs))
        except Exception as e:  # un modelo que falla no debe voltear el benchmark
            print(f"   falló: {type(e).__name__}: {e}", flush=True)
    lines = [f"# Benchmark de modelos ({date.today()})", "",
             "Métrica de calidad = cobertura promedio de conceptos esperados (0–1) en las preguntas del set.", "",
             "| Modelo | Calidad | Rechaza off-topic | Latencia prom. (s) | Tokens prompt | Tokens salida |",
             "|---|---|---|---|---|---|"]
    for r in results:
        lines.append(f"| `{r['model']}` | {r['quality']:.2f} | {'sí' if r['offtopic_ok'] else 'no'} | "
                     f"{r['latency_s']:.1f} | {r['ptok']:.0f} | {r['ctok']:.0f} |")
    lines += ["", "## Detalle por pregunta", ""]
    for r in results:
        lines += [f"### `{r['model']}`", "", "| Pregunta | Score |", "|---|---|"]
        lines += [f"| {x['q']} | {x['score']:.2f} |" for x in r["rows"]]
        lines.append("")
    out = RESULTS / "models.md"
    out.write_text("\n".join(lines), encoding="utf-8")
    print(f"Escrito {out}")


if __name__ == "__main__":
    asyncio.run(main(sys.argv[1:] or ["llama3.2"]))
