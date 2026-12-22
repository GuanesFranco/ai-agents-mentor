---
name: kb-update-and-eval
description: >-
  Procedimiento estándar para agregar o actualizar documentos PDF de IAM en data/raw/,
  reindexar ChromaDB, validar la recuperación híbrida ES->EN, ajustar el glosario si hace
  falta y correr tests, linter y benchmarks.
---

# Actualización y evaluación de la base de conocimiento

Usá este procedimiento cada vez que agregues, reemplaces o elimines PDFs en `data/raw/`, o cuando modifiques `chunk_size`, `chunk_overlap`, `embedding_model` o `GLOSSARY`.

## 1. Reindexar documentos

1. Colocá los nuevos PDFs en `data/raw/` (sin modificar ni borrar fuentes existentes salvo reemplazo intencional).
2. Reconstruí la colección de ChromaDB de forma idempotente:

   ```bash
   PYTHONPATH=src python -m agents_mentor ingest
   ```

   Verificá en la salida el conteo de chunks por archivo y que ningún PDF haya fallado al parsearse.

## 2. Verificar recuperación híbrida (ES → EN)

1. Probá 3–5 preguntas representativas en español (incluyendo siglas y términos nuevos) con el script de diagnóstico:

   ```bash
   PYTHONPATH=src HF_HUB_OFFLINE=1 python scripts/probe_retrieval.py \
     "¿Qué es <nuevo concepto>?" \
     "receta de milanesas"
   ```

2. Revisá:
   - El chunk correcto aparece en el top-3 con score ≥ `0.35`.
   - La pregunta off-topic (`"receta de milanesas"`) queda por debajo de `MIN_RELEVANCE` (`0.25`).
   - Los chunks no contienen puntos de relleno de índices (`.....`) ni artefactos de OCR.
3. Si una pregunta en español falla por vocabulario (PDF en inglés), agregá el par mínimo en `GLOSSARY` dentro de `src/agents_mentor/retrieval/retriever.py` y volvé a ejecutar el probe (no requiere reindexar).

## 3. Calidad de código y tests offline

```bash
python -m ruff check .
python -m pytest -q
```

Ambos deben pasar sin errores antes de evaluar con un LLM real.

## 4. Refrescar evaluación y documentación (opcional si cambió el corpus)

1. Si agregaste temas clave, sumá casos de prueba en `benchmarks/eval_set.json`.
2. Con Ollama activo (`http://localhost:11434`), corré:

   ```bash
   PYTHONPATH=src:. HF_HUB_OFFLINE=1 python -m benchmarks.run_models qwen2.5:3b llama3.2
   PYTHONPATH=src:. HF_HUB_OFFLINE=1 python -m benchmarks.run_memory qwen2.5:3b
   PYTHONPATH=src:. HF_HUB_OFFLINE=1 python -m scripts.run_conversational_tests
   ```

3. Actualizá los resumenes en `README.md` y `docs/decisiones.md` solo si cambian las conclusiones empíricas.
