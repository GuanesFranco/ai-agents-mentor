# AI Agents Mentor

> **Demo pública en vivo (AWS CloudFront + Lambda `us-east-2` + Groq `qwen/qwen3.8-27b`):** https://d1nj8cdkeyh0rq.cloudfront.net/

Asistente conversacional **RAG** construido desde cero en Python para aprender a **diseñar, configurar y evaluar agentes de IA** (workflows vs. agentes, `SKILL.md`, `AGENTS.md`, *context engineering*, memoria, *harness engineering*, diseño de herramientas, **MCP**, sistemas multi-agente, evaluaciones y seguridad **OWASP**).

El proyecto está pensado como referencia práctica de arquitectura de IA en producción: **sin frameworks opacos** (sin LangChain ni LlamaIndex), con **tres estrategias de memoria conversacional implementadas desde cero en la API**, recuperación híbrida cross-lingual **ES → EN**, **defensa en profundidad en 6 capas** y **despliegue serverless 100% Always Free (USD 0,00/mes) en AWS**.

---

## 1. La idea y el problema que resuelve

Quien empieza a construir agentes de IA suele encontrarse con documentación oficial dispersa en inglés (Anthropic, OpenAI, especificaciones de `SKILL.md`, `AGENTS.md`, `MCP`, OWASP) y con la duda práctica de cómo bajar esos conceptos a configuración real sin caer en sobre-ingeniería.

**AI Agents Mentor** reúne las **10 guías y especificaciones oficiales** más relevantes en una base documental indexada (**332 chunks** en ChromaDB) y permite consultarlas en español con **citas verificables (documento y página)**, plantillas concretas y seguimiento conversacional en tiempo real.

---

## 2. Cómo funciona por dentro (Arquitectura de aplicación)

Seguimos el principio de **Workflow Nivel 2** (*Anthropic — Building Effective Agents*): los pasos críticos (ingesta, recuperación, memoria, reescritura de seguimientos y validación) son **código Python determinístico y testeable**; el LLM interviene únicamente para redactar la respuesta fundamentada en el contexto o manejar la capa conversacional sin alucinar hechos.

```mermaid
flowchart LR
    U["Usuario (navegador)"] -->|"1. HTTPS"| CF["Amazon CloudFront + Edge Guard (USD 0)"]
    CF -->|"Scanner / ruta o método inválido / >16 KB"| BLK["Bloqueo en borde 403/404/405/413 (sin despertar Lambda)"]
    CF -->|"2. Ruta válida + X-Origin-Verify"| API["FastAPI en AWS Lambda (main.py)"]
    API -->|"3. Valida origen + Rate limit IP/global"| SVC["ChatService (chat.py)"]
    SVC -->|"4. Pide historial"| MEM[("Memoria propia (vector / buffer / summary)")]
    SVC -->|"5. Expande siglas + busca fragmentos"| RET["Retriever híbrido (Chroma + BM25 + glosario)"]
    RET -->|"Sin documentos relevantes"| FB["Fallback conversacional estricto (saludos sí / off-topic rechazado)"]
    RET -->|"Top-5 chunks (>= 0.25)"| LLM["LLM Open Source (Ollama local o Groq qwen/qwen3.8-27b)"]
    FB --> LLM
    LLM -->|"6. Respuesta + citas (reintentos con Retry-After)"| SVC
    SVC -->|"7. Guarda turno"| MEM
```

### Cómo aplicamos cada bloque técnico

| Componente | Implementación | Decisión técnica clave |
|---|---|---|
| **Ingesta offline** | `src/agents_mentor/ingestion/pipeline.py` | Extrae texto de los 10 PDF con PyMuPDF, limpia artefactos, divide en chunks de ~900 caracteres (solapamiento 150) y genera **332 chunks** idempotentes con embeddings ONNX (`paraphrase-multilingual-MiniLM-L12-v2`, sin PyTorch). |
| **RAG híbrido ES → EN** | `src/agents_mentor/retrieval/retriever.py` | Las guías están en inglés y las consultas en español. Combina **70% similitud vectorial multilingüe + 30% BM25 con glosario ES→EN** y expansión determinística de siglas (`MCP`, `SKILL.md`, `AGENTS.md`, `OWASP`, `HITL`, `RAG`). |
| **Memoria propia (3 estrategias)** | `src/agents_mentor/memory/strategies.py` | Implementadas 100% en Python y seleccionables en vivo desde **Ajustes**: **`vector`** (ChromaDB por sesión, defecto), **`buffer`** (ventana deslizante literal) y **`summary`** (resumen incremental vía LLM). Aisladas por `session_id` con inspección y borrado completo (`GET`/`DELETE /sessions/{id}`). |
| **Capa conversacional y anti-alucinación** | `src/agents_mentor/services/chat.py` | Si hay documentos relevantes, responde estrictamente desde el `CONTEXTO` con citas. Si no hay hits, un **fallback conversacional estricto** responde natural a cualquier saludo/consulta de temas (sin regex frágiles) pero prohíbe contestar preguntas fuera de dominio. |
| **Cliente LLM resiliente** | `src/agents_mentor/llm/clients.py` | Intercambiable por variables de entorno entre **Ollama local** (`qwen2.5:3b`) y APIs open source compatibles con OpenAI (**Groq** `qwen/qwen3.8-27b`). Reintentos exponenciales con *jitter* respetando el header `Retry-After` ante `429`. |
| **UI web estilo chat** | `src/agents_mentor/api/static/` | Interfaz minimalista oscura con historial de conversaciones en `localStorage`, popover discreto de memoria, chips de citas con página, botón copiar y renderizador Markdown protegido contra XSS. |

---

## 3. Cómo lo desplegamos y blindamos en AWS (USD 0,00 Always Free)

El despliegue en producción corre en **AWS (`us-east-2`)** bajo arquitectura *serverless* que **escala a cero** cuando nadie usa el bot, usando exclusivamente servicios dentro del **Always Free Tier** y con **CI/CD sin llaves estáticas** (federación **OIDC**).

```mermaid
flowchart TD
    GH["GitHub Actions (deploy-aws.yml)"] -->|"1. JWT OIDC (cero access keys)"| STS["AWS IAM + STS (Rol temporal)"]
    STS -->|"2. Template empaquetado"| S3["Amazon S3 (SAM)"]
    STS -->|"3. Imagen Docker (Lifecycle: 2 imgs)"| ECR["Amazon ECR"]
    STS -->|"4. Infrastructure as Code"| CFN["AWS CloudFormation / SAM"]
    CFN --> LAM["AWS Lambda (Container Image 1536 MB)"]
    ECR --> LAM
    USER["Usuario en internet"] -->|"HTTPS (HTTP/2+3)"| CF["Amazon CloudFront + Edge Guard Function"]
    CF -->|"Solo rutas válidas + X-Origin-Verify"| FURL["Lambda Function URL (acceso directo = 403)"]
    FURL --> LAM
    LAM -->|"Logs (14 días) + Dashboard + 2 Alarmas"| CW["Amazon CloudWatch"]
    LAM -->|"Inferencia open source"| GROQ["Groq API (qwen/qwen3.8-27b)"]
    BUD["AWS Budgets (alerta email > USD 0,01)"] -.->|"Control de gasto"| CFN
```

### Detalle de ingeniería en Lambda (filesystem de solo lectura)
En AWS Lambda el directorio `/app` es de solo lectura y solo `/tmp` admite escritura. `Dockerfile.lambda` pre-descarga el modelo ONNX e indexa los 10 PDF en *build time*. En cada *cold start*, `resolve_chroma_dir()` (`src/agents_mentor/storage/vectorstore.py`) copia los ~5.5 MB del índice a `/tmp/agents_chroma` una única vez para habilitar SQLite WAL y la memoria vectorial sin latencia extra en invocaciones *warm*.

### Defensa en profundidad y control de costos (6 capas a USD 0,00)

| Capa | Servicio / Implementación | Qué protege | Costo |
|---|---|---|---|
| **1. Borde CDN & DDoS** | **Amazon CloudFront** + `SecurityHeadersPolicy` + Shield Standard | HTTPS obligatorio, distribución global, ocultamiento del origen | USD 0 *(1 TB / 10M req/mes Always Free)* |
| **2. Edge Security Guard** | **CloudFront Function** (`aws/cloudfront-edge-guard.js`) | Mini-WAF en el borde: allowlist exacta de rutas/métodos, bloquea scanners (`/.env`, `/wp-admin`, `/docs`, `sqlmap`, `nikto`, `nuclei`), `Content-Type` inválido (`415`) y payloads >16 KB (`413`) **sin despertar Lambda** | USD 0 *(2M invocaciones/mes Always Free)* |
| **3. Anti-bypass de origen** | Header secreto `X-Origin-Verify` + `hmac.compare_digest` | Rechaza con `403` cualquier request directa a `*.lambda-url.*.on.aws` | USD 0 |
| **4. Aplicación (FastAPI)** | `src/agents_mentor/api/main.py` | Rate limit por IP (`20/min`) + tope global (`60/min`), headers `CSP`/`HSTS`/`X-Frame-Options: DENY`, CORS acotado al dominio público y `/docs` desactivado | USD 0 |
| **5. CI/CD sin credenciales fijas** | `aws/oidc-github-role.yaml` + GitHub Actions | Rol IAM temporal vía OIDC acotado únicamente a `GuanesFranco/ai-agents-mentor` rama `main` | USD 0 |
| **6. FinOps & Observabilidad** | **ECR Lifecycle** (2 imágenes) + **CloudWatch** (Logs 14d, Dashboard y 2 Alarmas) + **AWS Budgets** | Evita crecimiento silencioso de disco/logs, monitorea tráfico/latencia/errores sin guardar prompts privados y alerta por email ante cualquier gasto > USD 0,01 | USD 0 *(Always Free)* |

---

## 4. Base de conocimiento (10 fuentes oficiales)

Todos los documentos viven en `data/raw/` (**332 chunks** indexados):

| Documento | Temas principales |
|---|---|
| `OpenAI_PracticalGuideToBuildingAgents.pdf` | Fundamentos de agentes, modelo + herramientas + instrucciones, single vs. multi-agent y guardrails |
| `Anthropic_BuildingEffectiveAgents.pdf` | Workflows vs. agentes autónomos, *prompt chaining*, *routing*, *orchestrator-workers* y *evaluator-optimizer* |
| `Anthropic_ContextEngineering.pdf` | *Context engineering*, degradación de contexto (*context rot*), compactación y notas estructuradas |
| `Anthropic_HarnessesLongRunningAgents.pdf` | *Harness engineering*, agente inicializador vs. agente ejecutor y memoria persistente entre sesiones |
| `Anthropic_WritingEffectiveTools.pdf` | Diseño de herramientas (*function calling*), nombres claros, respuestas eficientes en tokens y errores |
| `Anthropic_MultiAgentSystems.pdf` | Arquitectura multi-agente (orquestador + subagentes), paralelización y presupuesto de tokens |
| `Anthropic_AgentEvals.pdf` | Evaluaciones de agentes, *graders* determinísticos vs. LLM-as-judge y métricas `pass@k` / `pass^k` |
| `AgentSkills_Specification.pdf` | Estándar abierto **Agent Skills (`SKILL.md`)**, frontmatter YAML, `scripts/`/`references/` y *progressive disclosure* |
| `AgentsMD_InstructionsStandard.pdf` | Estándar abierto **`AGENTS.md`** como README para agentes de código (comandos, convenciones y límites) |
| `MCP_ArchitectureAndSecurity.pdf` | **Model Context Protocol (MCP)** (Host/Client/Server, Tools/Resources/Prompts) + **OWASP Top 10 for LLM Applications** |

---

## 5. Benchmarks y evaluación empírica

Evaluado en producción sobre las 8 preguntas de `benchmarks/eval_set.json` (7 técnicas sobre Ingeniería de Agentes + 1 fuera de tema). Reportes completos en [benchmarks/results/models.md](benchmarks/results/models.md) y [benchmarks/results/memory.md](benchmarks/results/memory.md).

| Modelo | Entorno | Calidad (0–1) | Rechaza off-topic | Latencia LLM |
|---|---|---|---|---|
| **`qwen/qwen3.8-27b`** | Producción AWS (`us-east-2` + Groq) | **1.00 (8/8)** | sí | **1.3–1.6 s** (consulta normal) |
| **`qwen2.5:3b`** | Local CPU (Ollama, selección base) | **0.88** | sí | 38.1 s |

En el benchmark comparativo de memoria (`vector` vs. `buffer` vs. `summary`), **`vector` (ChromaDB)** empató la precisión máxima de `buffer` (`0.86` global / `0.80` en seguimientos) reduciendo la latencia total en CPU un **34%**.

---

## 6. Cómo correrlo en local

### A. Python + Ollama (100% offline y gratis)

Requisitos: Python 3.11+ y [Ollama](https://ollama.com/).

```bash
git clone https://github.com/GuanesFranco/ai-agents-mentor.git
cd ai-agents-mentor
python -m venv .venv
# Windows: .venv\Scripts\activate   |   Linux/macOS: source .venv/bin/activate
pip install -r requirements-dev.txt
cp .env.example .env

ollama pull qwen2.5:3b
PYTHONPATH=src python -m agents_mentor ingest   # PowerShell: $env:PYTHONPATH="src"
PYTHONPATH=src python -m agents_mentor serve    # Abrir http://127.0.0.1:8000
```

### B. Docker Compose

```bash
cp .env.example .env
docker compose up --build
docker compose exec ollama ollama pull qwen2.5:3b
# Abrir http://localhost:8000
```

### C. API HTTP

| Método | Endpoint | Descripción |
|---|---|---|
| `GET` | `/health` | Estado del servicio, modelo y estrategia por defecto |
| `POST` | `/chat` | Consulta al asistente (`session_id`, `message`, `memory_strategy` opcional) |
| `GET` | `/sessions/{session_id}` | Estrategia activa y cantidad de turnos en la sesión |
| `DELETE` | `/sessions/{session_id}` | Reinicia la sesión y elimina su colección vectorial |

```bash
curl -X POST http://127.0.0.1:8000/chat \
  -H "Content-Type: application/json" \
  -d '{"session_id":"demo-1","message":"¿Cómo se estructura un SKILL.md?","memory_strategy":"vector"}'
```

---

## 7. Tests, calidad y documentación técnica

```bash
python -m ruff check .
python -m pytest -q
```

Los **35 tests** corren 100% offline con dobles determinísticos (`FakeLLM` y `FakeEmbedder`) cubriendo ingesta, recuperación híbrida/siglas, las 3 estrategias de memoria, clientes LLM con `Retry-After`, API REST, seguridad (`X-Origin-Verify`, rate limit IP/global, payload limit, headers), fallback conversacional y entrega de la UI.

- [docs/arquitectura.md](docs/arquitectura.md) — diagramas Mermaid detallados (flujo, secuencia, defensa en capas, retrieval híbrido, memoria e infraestructura AWS).
- [docs/decisiones.md](docs/decisiones.md) — trade-offs de ingeniería, RAG vs. fine-tuning, seguridad y limitaciones conocidas.
- [docs/deploy_aws.md](docs/deploy_aws.md) — guía paso a paso del despliegue serverless Always Free en AWS (CloudFront + Edge Guard + Lambda + SAM + OIDC).
- [docs/deploy.md](docs/deploy.md) — despliegue alternativo en Fly.io, Render, Hugging Face Spaces y Docker Compose.
- [finetune/README.md](finetune/README.md) — experimento opcional y reproducible de fine-tuning QLoRA (4-bit) + `sample_dataset.jsonl`.
