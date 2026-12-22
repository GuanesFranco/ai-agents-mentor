# AI Agents Mentor

> **Demo pública en vivo (Amazon CloudFront + AWS Lambda `us-east-2` + Groq `qwen/qwen3.8-27b`):** https://d1nj8cdkeyh0rq.cloudfront.net/

Asistente conversacional **RAG** pensado para aprender a **diseñar, configurar y evaluar agentes de IA desde cero** (workflows vs. agentes, `SKILL.md`, `AGENTS.md`, *context engineering*, memoria, *harness engineering*, diseño de herramientas, **MCP**, multi-agentes, evaluaciones y seguridad **OWASP**).

Construido con **FastAPI**, **ChromaDB**, recuperación híbrida (**embeddings multilingües + BM25 + glosario y expansión de siglas ES→EN**), **LLMs open source** y **tres estrategias de memoria conversacional implementadas desde cero en la API** (sin LangChain, LlamaIndex ni librerías con memoria integrada).

## Características principales

- **Base documental 100% abierta y oficial:** 10 documentos oficiales de OpenAI, Anthropic Engineering, Agent Skills (`agentskills.io`), `AGENTS.md`, Model Context Protocol (`modelcontextprotocol.io`) y OWASP Top 10 for LLM Applications (**332 chunks** indexados en ChromaDB).
- **RAG híbrido cross-lingual (ES → EN):** las guías oficiales están en inglés y las consultas se hacen en español. Combina `paraphrase-multilingual-MiniLM-L12-v2` (ONNX vía `fastembed`, sin PyTorch) con BM25, glosario técnico y expansión determinística de siglas (`MCP`, `SKILL.md`, `AGENTS.md`, `OWASP`, `HITL`, `RAG`).
- **Guardrails determinísticos (costo USD 0 antes del LLM):** umbral mínimo de relevancia (`min_relevance`) para rechazar preguntas fuera de tema sin invocar al LLM, reescritura determinística de preguntas de seguimiento cortas y defensa contra *prompt injection*.
- **Memoria propia e intercambiable en la API:** tres estrategias puras en Python (`vector`, `buffer`, `summary`) aisladas por `session_id`, seleccionables por petición (`memory_strategy`), con inspección y limpieza completa (`GET`/`DELETE /sessions/{id}`).
- **Soporte multi-proveedor open source:** corre 100% local vía **Ollama** (`qwen2.5:3b` por defecto) o en la nube vía cualquier API compatible con OpenAI que sirva modelos open source (p. ej. `qwen/qwen3.8-27b` en Groq con manejo automático de `Retry-After`).
- **UI web minimalista estilo chat:** barra lateral plegable con historial de conversaciones en `localStorage`, popover de **Ajustes** para alternar estrategias de memoria, citas verificables con fuente y página, botón copiar y renderizado Markdown protegido contra XSS.
- **Seguridad en capas y AWS Always Free (USD 0,00):** **Amazon CloudFront** + **CloudFront Edge Security Guard** (`aws/cloudfront-edge-guard.js`, 2M invocaciones/mes gratis) + bloqueo anti-bypass `X-Origin-Verify` + **AWS Lambda Container Image** (`Dockerfile.lambda`, `template.yaml` SAM) + CI/CD sin llaves estáticas vía **GitHub OIDC** + **ECR Lifecycle** + **CloudWatch Dashboard/Alarmas/Logs 14d** + **AWS Budgets** (alerta USD 0,01).
- **Fine-tuning QLoRA reproducible (opcional):** generación de dataset sintético en español (`finetune/build_dataset.py` + `finetune/sample_dataset.jsonl`), entrenamiento QLoRA 4-bit (`finetune/train_lora.py`) y plantilla `Modelfile.example` para Ollama.

## Arquitectura

```mermaid
flowchart LR
    U["Usuario"] -->|HTTPS| CF["Amazon CloudFront + Edge Guard (USD 0)"]
    CF -->|"X-Origin-Verify"| API["FastAPI + UI web (AWS Lambda)"]
    API --> SVC["ChatService"]
    SVC --> MEM[("Memoria propia (vector / buffer / summary)")]
    SVC --> RET["Retriever híbrido (vector + BM25 + glosario/siglas)"]
    RET --> CH[("ChromaDB (332 chunks)")]
    SVC --> LLM["LLM open source (Ollama / Groq qwen3.8-27b)"]
    subgraph Offline ["Ingesta offline"]
      PDF["10 guías oficiales de Agentes IA"] --> ING["Limpieza, chunking y embeddings"] --> CH
    end
```

Detalle completo de secuencia, capas de seguridad y componentes en [docs/arquitectura.md](docs/arquitectura.md).

## Base de conocimiento indexada (10 fuentes oficiales)

10 documentos oficiales y estándares abiertos en `data/raw/` (**332 chunks** en ChromaDB):

| Documento | Temas principales |
|---|---|
| `OpenAI_PracticalGuideToBuildingAgents.pdf` | Fundamentos de agentes, modelo + herramientas + instrucciones, single vs. multi-agent y guardrails |
| `Anthropic_BuildingEffectiveAgents.pdf` | Workflows vs. agentes autónomos, *prompt chaining*, *routing*, *orchestrator-workers* y *evaluator-optimizer* |
| `Anthropic_ContextEngineering.pdf` | *Context engineering*, degradación de contexto (*context rot*), compactación y notas estructuradas |
| `Anthropic_HarnessesLongRunningAgents.pdf` | *Harness engineering*, agente inicializador vs. agente de código y memoria persistente entre sesiones |
| `Anthropic_WritingEffectiveTools.pdf` | Diseño de herramientas (*function calling*), nombres claros, respuestas eficientes en tokens y errores |
| `Anthropic_MultiAgentSystems.pdf` | Arquitectura multi-agente (orquestador + subagentes), paralelización y presupuesto de tokens |
| `Anthropic_AgentEvals.pdf` | Evaluaciones de agentes, *graders* determinísticos vs. LLM-as-judge y métricas `pass@k` / `pass^k` |
| `AgentSkills_Specification.pdf` | Estándar abierto **Agent Skills (`SKILL.md`)**, frontmatter YAML, carpetas (`scripts/`, `references/`) y *progressive disclosure* |
| `AgentsMD_InstructionsStandard.pdf` | Estándar abierto **`AGENTS.md`** como README para agentes de código (comandos, convenciones y límites) |
| `MCP_ArchitectureAndSecurity.pdf` | **Model Context Protocol (MCP)** (Host/Client/Server, Tools/Resources/Prompts) + **OWASP Top 10 for LLM Applications** |

## Inicio rápido

### A. Local con Python + Ollama

Requisitos: Python 3.11+ y [Ollama](https://ollama.com/) instalado.

```bash
pip install -r requirements-dev.txt
cp .env.example .env

# Descargar modelo local open source
ollama pull qwen2.5:3b

# Indexar los 10 PDF en ChromaDB
PYTHONPATH=src python -m agents_mentor ingest   # PowerShell: $env:PYTHONPATH="src"

# Levantar API + UI en http://127.0.0.1:8000
PYTHONPATH=src python -m agents_mentor serve
```

### B. Local con Docker Compose

```bash
cp .env.example .env   # opcional
docker compose up --build
docker compose exec ollama ollama pull qwen2.5:3b
# Abrir http://localhost:8000
```

### C. API open source en la nube (sin GPU local)

```env
LLM_PROVIDER=openai_compat
OPENAI_COMPAT_BASE_URL=https://api.groq.com/openai/v1
LLM_MODEL=qwen/qwen3.8-27b
OPENAI_COMPAT_API_KEY=<tu_api_key>
```

Guía serverless en AWS (USD 0 Always Free + OIDC): [docs/deploy_aws.md](docs/deploy_aws.md). Otras plataformas: [docs/deploy.md](docs/deploy.md).

## API HTTP

| Método | Endpoint | Descripción |
|---|---|---|
| `GET` | `/health` | Estado del servicio, modelo y estrategia por defecto |
| `POST` | `/chat` | Consulta al asistente (`session_id`, `message`, `memory_strategy` opcional) |
| `GET` | `/sessions/{session_id}` | Estrategia activa y cantidad de turnos en la sesión |
| `DELETE` | `/sessions/{session_id}` | Reinicia la sesión y elimina su colección vectorial (si aplica) |

```bash
curl -X POST http://127.0.0.1:8000/chat \
  -H "Content-Type: application/json" \
  -d '{"session_id":"demo-1","message":"¿Cómo se estructura un SKILL.md?","memory_strategy":"vector"}'
```

## Benchmarks y evaluación

Evaluado en vivo sobre el set de 8 preguntas de `benchmarks/eval_set.json` (7 de Ingeniería de Agentes + 1 fuera de tema). Reporte completo en [benchmarks/results/models.md](benchmarks/results/models.md) y comparativa de memoria en [benchmarks/results/memory.md](benchmarks/results/memory.md).

| Modelo | Entorno | Calidad (0–1) | Rechaza off-topic | Latencia LLM |
|---|---|---|---|---|
| **`qwen/qwen3.8-27b`** | Producción AWS (`us-east-2` + Groq) | **1.00 (8/8)** | sí (0 tok) | **1.3–1.6 s** (consulta normal) |
| **`qwen2.5:3b`** | Local CPU (Ollama, selección base) | **0.88** | sí (0 tok) | 38.1 s |

En el benchmark de estrategias de memoria (`vector` vs. `buffer` vs. `summary`), **`vector` (ChromaDB)** empató la precisión máxima de `buffer` (`0.86` global / `0.80` en seguimientos) reduciendo la latencia total en CPU un **34%**.

## Tests y calidad

```bash
python -m ruff check .
python -m pytest -q
```

Los 35 tests corren 100% offline con dobles determinísticos (`FakeLLM` y `FakeEmbedder`) cubriendo ingesta, recuperación híbrida/siglas, las 3 estrategias de memoria, clientes LLM con retries/`Retry-After`, API REST, seguridad (`X-Origin-Verify`, rate limit, payload limit, headers), guardrails off-topic y entrega de la UI.

## Documentación adicional

- [docs/arquitectura.md](docs/arquitectura.md) — diagramas Mermaid de flujo, secuencia, defensa en capas, retrieval híbrido y memoria.
- [docs/decisiones.md](docs/decisiones.md) — trade-offs de arquitectura, seguridad, RAG vs. fine-tuning y limitaciones conocidas.
- [docs/deploy_aws.md](docs/deploy_aws.md) — despliegue serverless en AWS CloudFront + Lambda (Container Image + SAM + OIDC, USD 0 Always Free).
- [docs/deploy.md](docs/deploy.md) — despliegue en Fly.io, Render, Hugging Face Spaces y Docker Compose.
- [finetune/README.md](finetune/README.md) — guía del experimento opcional con QLoRA y `sample_dataset.jsonl`.
