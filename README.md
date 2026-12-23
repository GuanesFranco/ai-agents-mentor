# AI Agents Mentor

> **Demo en vivo:** https://d1nj8cdkeyh0rq.cloudfront.net/

Asistente conversacional con **RAG** hecho en Python para aprender a diseñar, configurar y evaluar agentes de IA desde cero (workflows vs. agentes, `SKILL.md`, `AGENTS.md`, manejo de contexto, memoria, herramientas, **MCP**, multi-agentes y seguridad **OWASP**).

Está armado sin frameworks pesados (sin LangChain ni LlamaIndex), con **3 estrategias de memoria hechas a mano en la API**, búsqueda híbrida sobre 10 guías oficiales y despliegue serverless en **AWS**.

---

## 1. La idea

Quien arranca a armar agentes de IA suele chocar con documentación oficial suelta en inglés (OpenAI, Anthropic, estándares de `SKILL.md`, `AGENTS.md`, `MCP` y OWASP) y le cuesta bajar todo eso a una configuración real.

**AI Agents Mentor** junta esas **10 guías oficiales** (**332 fragmentos** en ChromaDB) y te deja consultarlas en español con **citas exactas de documento y página**, ejemplos concretos y memoria de conversación.

---

## 2. Cómo funciona por dentro

La aplicación sigue un flujo de pasos fijos en Python: la ingesta, la búsqueda, la memoria y las validaciones corren como código normal y testeable. El modelo de lenguaje (LLM) entra solo al final para redactar la respuesta en base al contexto recuperado o para manejar saludos y rechazos fuera de tema sin inventar datos.

```mermaid
flowchart LR
    U["Usuario (navegador)"] -->|"1. HTTPS"| CF["AWS WAF + CloudFront + Edge Guard"]
    CF -->|"Escaneo / ruta o método inválido / >16 KB"| BLK["Bloqueo en el borde (403/404/405/413)"]
    CF -->|"2. Ruta válida + X-Origin-Verify"| API["FastAPI en AWS Lambda"]
    API -->|"3. Valida origen + Rate limit"| SVC["ChatService"]
    SVC -->|"4. Trae historial"| MEM[("Memoria propia (vector / buffer / summary)")]
    SVC -->|"5. Expande siglas y busca"| RET["Buscador híbrido (Chroma + BM25 + glosario)"]
    RET -->|"Sin documentos relevantes"| FB["Fallback estricto (saludos sí, fuera de tema no)"]
    RET -->|"Top-5 fragmentos (>= 0.25)"| LLM["LLM open source (Ollama local o Groq)"]
    FB --> LLM
    LLM -->|"6. Respuesta con citas"| SVC
    SVC -->|"7. Guarda el turno"| MEM
```

### Cómo aplicamos cada parte

| Parte | Módulo | Qué hace |
|---|---|---|
| **Ingesta** | `src/agents_mentor/ingestion/pipeline.py` | Lee los 10 PDF con PyMuPDF, limpia el texto, lo divide en fragmentos de ~900 caracteres con solapamiento y guarda **332 fragmentos** en ChromaDB usando embeddings ONNX (`paraphrase-multilingual-MiniLM-L12-v2`, sin PyTorch). |
| **Búsqueda híbrida** | `src/agents_mentor/retrieval/retriever.py` | Las guías están en inglés y las preguntas en español. Combina **70% similitud semántica + 30% BM25** con glosario español-inglés y expansión de siglas (`MCP`, `SKILL.md`, `AGENTS.md`, `OWASP`, `HITL`, `RAG`). |
| **Memoria propia** | `src/agents_mentor/memory/strategies.py` | Tres estrategias hechas en Python que podés cambiar en vivo desde **Ajustes**: **`vector`** (ChromaDB por sesión, por defecto), **`buffer`** (últimos turnos literales) y **`summary`** (resumen progresivo). Cada sesión está aislada por `session_id` y se puede inspeccionar o borrar (`GET`/`DELETE /sessions/{id}`). |
| **Control de respuestas** | `src/agents_mentor/services/chat.py` | Si hay documentos relevantes, responde solo con ese contexto y cita fuente y página. Si no hay resultados, un prompt de respaldo responde natural a saludos o dudas generales sobre el asistente, pero bloquea cualquier pregunta fuera del dominio. |
| **Cliente LLM** | `src/agents_mentor/llm/clients.py` | Funciona con **Ollama** en local (`qwen2.5:3b`) o con cualquier API compatible con OpenAI en la nube (**Groq** con `qwen/qwen3.8-27b`). Incluye reintentos automáticos respetando `Retry-After` si el proveedor limita ráfagas. |
| **Interfaz web** | `src/agents_mentor/api/static/` | Interfaz oscura estilo chat con historial en `localStorage`, selector de memoria, chips de fuentes con número de página, botón de copiar y Markdown protegido contra XSS. |

---

## 3. Cómo lo desplegamos en AWS

La aplicación corre en **AWS (`us-east-2`)** con arquitectura serverless y despliegue automático desde GitHub Actions sin guardar llaves fijas (usando **OIDC**).

```mermaid
flowchart TD
    GH["GitHub Actions (deploy-aws.yml)"] -->|"1. Token OIDC (sin llaves fijas)"| STS["AWS IAM + STS (Rol temporal)"]
    STS -->|"2. Template SAM"| S3["Amazon S3"]
    STS -->|"3. Imagen Docker (Lifecycle: últimas 2)"| ECR["Amazon ECR"]
    STS -->|"4. Infraestructura como código"| CFN["AWS CloudFormation / SAM"]
    CFN --> LAM["AWS Lambda (Container Image 1536 MB)"]
    ECR --> LAM
    USER["Usuario"] -->|"HTTPS"| CF["AWS WAF + CloudFront + Edge Guard"]
    CF -->|"Rutas válidas + X-Origin-Verify"| FURL["Lambda Function URL (directo = 403)"]
    FURL --> LAM
    LAM -->|"Logs (14 días) + Dashboard + Alarmas"| CW["Amazon CloudWatch"]
    LAM -->|"Llamada al modelo"| GROQ["Groq API (qwen/qwen3.8-27b)"]
```

### Decisiones clave del despliegue

- **ChromaDB en Lambda:** en AWS Lambda el directorio `/app` es de solo lectura y solo `/tmp` permite escribir. El contenedor (`Dockerfile.lambda`) baja el modelo ONNX e indexa los 10 PDF al construirse. Al arrancar la instancia, `resolve_chroma_dir()` copia el índice (~5.5 MB) a `/tmp/agents_chroma` una sola vez para que SQLite y la memoria vectorial funcionen sin problemas.
- **Seguridad por capas:**
  - **AWS WAF (`aws/waf-web-acl.json`):** firewall administrado delante de CloudFront con rate limit distribuido en el borde (100 req / 5 min por IP), lista de reputación de IPs/botnets de Amazon (`AmazonIpReputationList`) y reglas OWASP (`CommonRuleSet` y `KnownBadInputsRuleSet`).
  - **Amazon CloudFront + CloudFront Function (`aws/cloudfront-edge-guard.js`):** corre en el borde antes de llegar a Lambda. Solo deja pasar rutas y métodos válidos, bloquea scanners conocidos (`/.env`, `/wp-admin`, `/docs`, `sqlmap`, `nikto`, `nuclei`), valida `Content-Type` y rechaza mensajes mayores a 16 KB.
  - **Bloqueo de acceso directo:** CloudFront agrega el header secreto `X-Origin-Verify`. Si alguien intenta entrar directo a la URL de Lambda, FastAPI responde `403`.
  - **Protección en FastAPI y dependencias:** límite de consultas por IP real (`CloudFront-Viewer-Address`, `20/min`) y global (`60/min`) en `/chat` y `/sessions`, tope de sesiones en memoria (`max_sessions=256`), headers de seguridad (`CSP`, `HSTS`, `X-Frame-Options: DENY`), CORS restringido, `/docs` desactivado y alertas automáticas con **Dependabot**.
- **Monitoreo y orden:** CloudWatch registra tráfico, latencia, tokens y errores (sin guardar el texto privado que escribe el usuario) con un dashboard, 2 alarmas y retención de logs a 14 días. ECR mantiene automáticamente solo las últimas 2 imágenes Docker.

---

## 4. Base documental (10 guías oficiales)

Los documentos están en `data/raw/` (**332 fragmentos** indexados):

| Documento | Qué cubre |
|---|---|
| `OpenAI_PracticalGuideToBuildingAgents.pdf` | Fundamentos de agentes, modelo + herramientas + instrucciones, single vs. multi-agente y guardrails |
| `Anthropic_BuildingEffectiveAgents.pdf` | Workflows vs. agentes autónomos, *prompt chaining*, *routing*, *orchestrator-workers* y *evaluator-optimizer* |
| `Anthropic_ContextEngineering.pdf` | Manejo de contexto, degradación (*context rot*), compactación y notas estructuradas |
| `Anthropic_HarnessesLongRunningAgents.pdf` | *Harness engineering*, agente inicializador vs. ejecutor y estado persistente entre sesiones |
| `Anthropic_WritingEffectiveTools.pdf` | Diseño de herramientas, nombres claros, respuestas cortas y manejo de errores |
| `Anthropic_MultiAgentSystems.pdf` | Sistemas multi-agente (orquestador + subagentes), paralelización y control de tokens |
| `Anthropic_AgentEvals.pdf` | Evaluación de agentes, *graders* determinísticos vs. LLM y métricas `pass@k` / `pass^k` |
| `AgentSkills_Specification.pdf` | Estándar **Agent Skills (`SKILL.md`)**, YAML frontmatter, `scripts/`/`references/` y carga progresiva |
| `AgentsMD_InstructionsStandard.pdf` | Estándar **`AGENTS.md`** para dar contexto, comandos y reglas a agentes de código |
| `MCP_ArchitectureAndSecurity.pdf` | **Model Context Protocol (MCP)** (Host/Client/Server, Tools/Resources/Prompts) y **OWASP Top 10 for LLM** |

---

## 5. Benchmarks

Evaluado sobre las 8 preguntas de `benchmarks/eval_set.json` (7 técnicas y 1 fuera de tema). El detalle completo está en [benchmarks/results/models.md](benchmarks/results/models.md) y [benchmarks/results/memory.md](benchmarks/results/memory.md).

| Modelo | Entorno | Calidad (0–1) | Rechaza fuera de tema | Latencia LLM |
|---|---|---|---|---|
| **`qwen/qwen3.8-27b`** | Producción AWS (`us-east-2` + Groq) | **1.00 (8/8)** | sí | **1.3–1.6 s** |
| **`qwen2.5:3b`** | Local en CPU (Ollama) | **0.88** | sí | 38.1 s |

En la comparativa de memoria (`vector`, `buffer` y `summary`), **`vector`** empató la mejor calidad (`0.86` global y `0.80` en preguntas de seguimiento) bajando la latencia en CPU un **34%**.

---

## 6. Cómo correrlo en local

### Con Python y Ollama

Requisitos: Python 3.11+ y [Ollama](https://ollama.com/).

```bash
git clone https://github.com/GuanesFranco/ai-agents-mentor.git
cd ai-agents-mentor
python -m venv .venv
# Windows: .venv\Scripts\activate  |  Linux/macOS: source .venv/bin/activate
pip install -r requirements-dev.txt
cp .env.example .env

ollama pull qwen2.5:3b
PYTHONPATH=src python -m agents_mentor ingest   # PowerShell: $env:PYTHONPATH="src"
PYTHONPATH=src python -m agents_mentor serve    # Abrir http://127.0.0.1:8000
```

### Con Docker Compose

```bash
cp .env.example .env
docker compose up --build
docker compose exec ollama ollama pull qwen2.5:3b
# Abrir http://localhost:8000
```

### Endpoints principales

| Método | Ruta | Qué hace |
|---|---|---|
| `GET` | `/health` | Estado del servicio, modelo y estrategia por defecto |
| `POST` | `/chat` | Envía una consulta (`session_id`, `message` y `memory_strategy` opcional) |
| `GET` | `/sessions/{session_id}` | Estrategia activa y cantidad de turnos de la sesión |
| `DELETE` | `/sessions/{session_id}` | Reinicia la sesión y borra su colección vectorial |

```bash
curl -X POST http://127.0.0.1:8000/chat \
  -H "Content-Type: application/json" \
  -d '{"session_id":"demo-1","message":"¿Cómo se estructura un SKILL.md?","memory_strategy":"vector"}'
```

---

## 7. Tests y documentación extra

```bash
python -m ruff check .
python -m pytest -q
```

Los **35 tests** corren 100% offline con dobles (`FakeLLM` y `FakeEmbedder`) y cubren ingesta, búsqueda híbrida, las 3 memorias, cliente LLM con reintentos, API, seguridad y UI.

- [docs/arquitectura.md](docs/arquitectura.md) — diagramas de flujo, secuencia, búsqueda híbrida, memoria y despliegue en AWS.
- [docs/decisiones.md](docs/decisiones.md) — por qué se eligió cada tecnología y qué trade-offs tiene.
- [docs/deploy_aws.md](docs/deploy_aws.md) — guía paso a paso del despliegue serverless en AWS.
- [docs/deploy.md](docs/deploy.md) — opciones alternativas con Docker, Fly.io, Render y Hugging Face Spaces.
- [finetune/README.md](finetune/README.md) — experimento opcional de fine-tuning QLoRA.
