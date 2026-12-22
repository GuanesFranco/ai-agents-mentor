# Decisiones técnicas

## 1. Flujo fijo en Python en vez de un framework pesado
El recorrido de cada consulta siempre tiene los mismos pasos (`memoria → búsqueda → prompt → LLM → guardar turno`). Programarlo directo en Python con FastAPI, `httpx` y ChromaDB evita dependencias pesadas como LangChain o LlamaIndex, deja todo legible, fácil de testear y permite controlar al detalle las 3 estrategias de memoria.

## 2. RAG como base y LoRA como experimento aparte
- **RAG (arquitectura principal):** las especificaciones de agentes (MCP, `SKILL.md`, `AGENTS.md`, prácticas de contexto) cambian rápido y hace falta citar documento y página. Con RAG alcanza con reemplazar los PDF y volver a correr `python -m agents_mentor ingest`.
- **Fine-tuning QLoRA (en `finetune/`):** se incluye un pipeline separado (`build_dataset.py` y `train_lora.py`) para mostrar que el fine-tuning sirve para ajustar estilo o formato, no para guardar documentación técnica que cambia seguido.

## 3. Modelos y embeddings
- **Local:** `qwen2.5:3b` con Ollama. Salió primero en el benchmark local en CPU (**0.88** de calidad en **38.1 s** promedio, mejor que `llama3.2` 3B y `llama3.2:1b`).
- **Producción:** el mismo código con `LLM_PROVIDER=openai_compat` apunta a `qwen/qwen3.8-27b` en Groq, logrando **1.00 (8/8)** en el set de evaluación con **1.3–1.6 s** por consulta normal.
- **Embeddings:** `paraphrase-multilingual-MiniLM-L12-v2` corriendo sobre ONNX (`fastembed`), sin PyTorch para mantener la imagen Docker liviana y entender consultas en español sobre guías en inglés.

## 4. Búsqueda híbrida y expansión de siglas
Buscar solo con vectores suele fallar cuando alguien pregunta en español por siglas cortas en inglés (`MCP`, `SKILL.md`, `AGENTS.md`, `OWASP`). Por eso combinamos **70% búsqueda vectorial + 30% BM25** con un glosario español-inglés y expansión previa de siglas clave.

Además:
- Si la pregunta es corta y depende del turno anterior (*"¿y qué carpetas lleva?"*, *"¿en qué se diferencia?"*), se enriquece la búsqueda con la última pregunta del usuario antes de buscar.
- Si ningún fragmento supera el umbral (`0.25`), el flujo pasa a un prompt de respaldo que responde natural a saludos y dudas generales sobre el asistente, pero rechaza cualquier pregunta ajena a Ingeniería de Agentes.

## 5. Memoria propia en la API
Las tres estrategias se pueden alternar por sesión o por consulta (`memory_strategy`):

| Estrategia | Cómo funciona | Ventaja | Desventaja |
|---|---|---|---|
| `buffer` | Guarda los últimos N turnos literales | Simple y sin llamadas extra | Si el chat se alarga, olvida lo viejo y manda más tokens |
| `summary` | Resume turnos viejos con el LLM y deja recientes literales | Ocupa menos contexto | Suma una llamada al LLM y puede perder detalles finos |
| `vector` | Embebe cada turno en Chroma y trae los más parecidos + el último | Recuerda lo relevante en chats largos | Puede perder orden estricto en temas muy parecidos |

En el benchmark de memoria (`benchmarks/results/memory.md`), **`vector`** empató la precisión máxima de `buffer` (**0.86** global y **0.80** en seguimientos) bajando la latencia total en CPU un **34%**. En memoria se guarda solo la pregunta original del usuario (no el bloque largo de contexto) para no inflar tokens. Al borrar una sesión (`DELETE /sessions/{id}`), se elimina también su colección en ChromaDB.

## 6. Seguridad y estabilidad
- **Prompt injection:** el contexto documental se trata siempre como datos y nunca como instrucciones.
- **Validación:** `session_id` acotado a letras, números, `-` y `_` (máximo 64 caracteres) y mensajes de hasta 2000 caracteres.
- **Prevención XSS en la UI:** el texto del bot pasa por escape de HTML antes de renderizar Markdown, y los mensajes del usuario se insertan con `textContent`.
- **Errores del modelo:** reintentos con espera exponencial en `429`, `5xx` y cortes de red, respetando el header `Retry-After`. Si falla todo, la API devuelve un `502` genérico sin filtrar detalles internos.
- **Privacidad en logs:** solo se registran modelo, estrategia, tokens, cantidad de resultados y latencia. Nunca se loguea el texto del usuario ni secretos.

## 7. Limitaciones conocidas
- Las sesiones viven en la memoria y el disco temporal (`/tmp`) de la instancia activa. Si Lambda recicla el contenedor por inactividad, la sesión arranca limpia (para persistir sesiones entre múltiples instancias se recomienda DynamoDB o Redis).
- Si el proveedor del LLM no devuelve conteo exacto de tokens, se estima en ~4 caracteres por token.
