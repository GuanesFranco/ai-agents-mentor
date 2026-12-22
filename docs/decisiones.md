# Decisiones de diseño

## 1. Arquitectura: workflow RAG, no agente
El flujo es fijo (`memoria → recuperación → prompt → LLM → memoria`) y solo la redacción de la respuesta necesita un LLM. Un agente con herramientas agregaría no-determinismo, latencia y costo sin beneficio. No se usan LangChain/LlamaIndex: el pipeline completo son líneas legibles, testeables y sin dependencias opacas (cumpliendo la restricción de no delegar la memoria a librerías externas).

## 2. "Entrenar el LLM con los documentos": RAG como base, LoRA como experimento
- **RAG (solución principal).** Con 10 PDF chicos y que cambian, RAG da respuestas **actualizadas y citables** sin reentrenar, algo que el fine-tuning no garantiza (memoriza mal hechos puntuales y alucina con seguridad). Actualizar el conocimiento = reindexar (`python -m agents_mentor ingest`).
- **Fine-tuning LoRA (experimento opcional).** `finetune/` genera un dataset de preguntas/respuestas sintéticas desde los chunks (`sample_dataset.jsonl` incluido) y entrena un adaptador QLoRA (`train_lora.py`). Sirve para adaptar *estilo y formato* (respuestas en español, ceñidas al contexto), no para inyectar hechos. Requiere GPU, por eso es un script aparte y no está en el camino crítico.

## 3. Modelos
- **LLM local por defecto:** **`qwen2.5:3b`** vía Ollama (sin costo, sin enviar datos a terceros). Se eligió en base al benchmark empírico (`benchmarks/results/models.md`): obtuvo la mejor calidad (**0.88**) y fue más rápido en CPU (**38.1 s** prom.) que `llama3.2` (**0.76** / **53.1 s**) y que `llama3.2:1b` (**0.69** / **33.4 s**). Los tres modelos rechazaron correctamente la pregunta fuera de tema.
- **Embeddings:** `paraphrase-multilingual-MiniLM-L12-v2` (ONNX vía `fastembed`, sin PyTorch → imagen Docker liviana). Necesario porque los documentos están en **inglés** y las preguntas en **español**.
- **Deploy web:** las plataformas gratuitas no tienen GPU; se usa el mismo código con `LLM_PROVIDER=openai_compat` apuntando a un proveedor que sirve modelos open source (p. ej. `llama-3.1-8b-instant` en Groq). Cambia solo una variable de entorno.

## 4. Recuperación híbrida
Prueba real sobre los PDF indexados: las consultas en español sobre documentación técnica en inglés con siglas cortas (`MCP`, `SKILL.md`, `AGENTS.md`, `OWASP`) pierden señal con búsqueda puramente vectorial. Se combinó **similitud vectorial multilingüe + BM25 + glosario y expansión determinística de siglas ES→EN** con fusión `0.7·vectorial + 0.3·léxico` (atenuando el aporte léxico cuando la similitud semántica es baja para evitar ruido fuera de tema). Resultado: **1.00 (8/8)** en el benchmark en producción. Todo es determinístico y gratis (corre antes del LLM).

Además:
- La ingesta normaliza guiones y artefactos de PDF para obtener **332 chunks** limpios a partir de las 10 guías oficiales.
- **Umbral de relevancia:** si ningún chunk lo supera, el bot responde que no encontró la información **sin llamar al LLM** (ahorra latencia y evita alucinaciones).
- **Seguimientos:** si la pregunta es corta y referencial ("¿y por qué?", "en ese flujo", "¿cómo lo armo?"), la consulta de búsqueda se enriquece con la pregunta anterior.

## 5. Memoria (implementada en la API, sin librerías con memoria)
Tres estrategias intercambiables en tiempo de ejecución (`MEMORY_STRATEGY` por defecto o `memory_strategy` en `POST /chat`), aisladas por `session_id`:

| Estrategia | Cómo funciona | Pros | Contras |
|---|---|---|---|
| `buffer` | Últimos N turnos literales | Simple, cero llamadas extra | Olvida lo viejo; tokens crecen hasta N |
| `summary` | Resumen incremental (vía LLM) + últimos turnos | Recuerda lo antiguo con pocos tokens | Una llamada extra al LLM; el resumen pierde detalle |
| `vector` | Cada turno se embebe en Chroma; se recuperan los más similares + el último turno | Recuerda lo *relevante* en conversaciones largas | Puede perder el hilo cronológico |

**Hallazgos del benchmark (`benchmarks/results/memory.md`, `llama3.2`, 7 turnos en 2 conversaciones):**
- **`vector`** empató la calidad global (**0.86**) y en seguimientos (**0.80**) de `buffer`, reduciendo la latencia total en CPU en **34%** (**269.5 s** vs **407.1 s**) y usando menos tokens de prompt (`7366` vs `7662`).
- **`summary`** logró el menor consumo de tokens de prompt (`7170`) y la menor latencia total (**248.9 s**), pero perdió detalle técnico en seguimientos (**0.60** vs **0.80**).

En memoria se guarda la **pregunta original** (no el prompt con contexto), para no inflar tokens. Al reiniciar una sesión (`DELETE /sessions/{id}`) o cambiar de estrategia, la colección vectorial de ChromaDB asociada se elimina explícitamente y `upsert` evita colisiones de IDs.

## 6. Robustez y seguridad
- **Prompt injection:** el prompt de sistema trata el contexto como *datos*, no instrucciones; prohíbe revelar instrucciones o cambiar de rol.
- **Validación:** `session_id` solo `[\w-]`, máximo 64 caracteres; mensaje ≤ 2000 caracteres.
- **Prevención XSS en la UI:** las respuestas del asistente pasan por un escape estricto de entidades HTML (`&`, `<`, `>`, `"`, `'`) *antes* de aplicar el formateo Markdown (listas, negritas, encabezados y bloques de código). Los mensajes de usuario y errores se insertan siempre con `textContent`.
- **Fallas del LLM:** reintentos con backoff exponencial + jitter solo en 429/5xx/red; el cliente recibe HTTP 502 genérico (sin filtrar detalles internos).
- **Secretos:** solo por variables de entorno (`SecretStr`); `.env` ignorado por git; contenedor ejecutado como usuario no-root (`app`) con caché de embeddings propio (`/app/.cache`).
- **Observabilidad:** cada turno loguea modelo, estrategia, tokens y latencia (sin el texto del usuario).

## 7. Limitaciones conocidas
- Las sesiones viven en memoria del proceso (con colecciones vectoriales persistidas en `data/chroma` para `vector`): al escalar a varias réplicas habría que usar Redis o un backend compartido.
- Los conteos de tokens son los del proveedor; si no los informa se estiman (~4 caracteres/token).
- En CPU, un modelo de 3B genera ~6–8 tokens/s: las respuestas tardan ~35–55 s. En producción o demo web se recomienda GPU o un proveedor open source hosteado (p. ej. Groq).
