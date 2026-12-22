# Arquitectura Técnica — AI Agents Mentor

## 1. Visión general de la aplicación

```mermaid
flowchart LR
    U["Usuario (navegador)"] -->|"1. HTTPS"| CF["Amazon CloudFront + Edge Guard (USD 0)"]
    CF -->|"Scanner / ruta o método inválido / >16 KB"| BLK["Bloqueo en borde 403/404/405/413"]
    CF -->|"2. Ruta válida + X-Origin-Verify"| API["FastAPI en AWS Lambda"]
    API -->|"3. Valida origen + Rate limit"| SVC["ChatService"]
    SVC --> MEM[("Memoria por sesión (vector / buffer / summary)")]
    SVC --> RET["Retriever híbrido"]
    RET --> CH[("ChromaDB (332 chunks + embeddings ONNX)")]
    RET -->|"Sin hits"| FB["Fallback conversacional estricto"]
    RET -->|"Top-5 chunks"| LLM["LLM open source (Ollama / Groq)"]
    FB --> LLM
    subgraph Offline ["Pipeline de ingesta (offline / build time)"]
      PDF["10 guías oficiales de Agentes IA"] --> ING["Limpieza, chunking y embeddings"] --> CH
    end
```

## 2. Flujo de un turno (secuencia)

```mermaid
sequenceDiagram
    participant C as Cliente
    participant E as CloudFront Edge Guard
    participant A as API (FastAPI / Lambda)
    participant S as ChatService
    participant M as Memoria
    participant R as Retriever
    participant L as LLM
    C->>E: POST /chat {session_id, message, memory_strategy?}
    E->>E: Valida ruta, método, Content-Type, <=16KB y User-Agent
    E->>A: Reenvía con header secreto X-Origin-Verify
    A->>A: Valida X-Origin-Verify + Rate limit IP/global + Pydantic
    A->>S: chat(session_id, message, memory_strategy)
    S->>M: context(message)
    M-->>S: historial (según estrategia)
    S->>S: Reescribe consulta si es seguimiento corto
    S->>R: search(query)
    R-->>S: top-k chunks con score
    alt sin chunks sobre el umbral (0.25)
        S->>L: [FALLBACK_SYSTEM_PROMPT + últimos turnos + mensaje]
        L-->>S: saludo natural o rechazo estricto off-topic
    else hay contexto documental
        S->>L: [SYSTEM_PROMPT + historial + CONTEXTO + pregunta]
        L-->>S: respuesta con citas + tokens + latencia
    end
    S->>M: add_turn(pregunta original, respuesta)
    S-->>A: ChatResponse (answer, sources, métricas)
    A-->>C: 200 JSON (con headers CSP/HSTS)
```

## 3. Recuperación híbrida cross-lingual (ES → EN)

```mermaid
flowchart TD
    Q["Pregunta en español"] --> ACR["Expansión de siglas (MCP, SKILL.md, AGENTS.md, OWASP...)"]
    ACR --> E["Embedding multilingüe (ONNX)"] --> V["Similitud coseno vs. 332 chunks"]
    ACR --> T["Tokenización + glosario ES a EN"] --> B["BM25"]
    V --> F["Fusión: 0.7 vec + 0.3 léxico (gate semántico)"]
    B --> F
    F --> K["Top-5"] --> Th{"¿score >= 0.25?"}
    Th -->|sí| CTX["Contexto documental para el LLM"]
    Th -->|no| FB["Fallback conversacional estricto"]
```

## 4. Estrategias de memoria (100% propias en Python)

```mermaid
flowchart LR
    subgraph Buffer ["Buffer"]
      b1["Últimos N turnos literales"]
    end
    subgraph Summary ["Summary"]
      s1["Resumen incremental vía LLM"] --- s2["Últimos turnos literales"]
    end
    subgraph Vector ["Vector (por defecto)"]
      v1["Cada turno embebido en Chroma"] --> v2["Top-k turnos similares + último turno"]
    end
```

## 5. Infraestructura serverless y CI/CD en AWS (USD 0 Always Free)

```mermaid
flowchart TD
    GH["GitHub Actions (deploy-aws.yml)"] -->|"1. JWT OIDC (sin llaves fijas)"| STS["AWS IAM + STS (Rol temporal)"]
    STS -->|"2. Template SAM"| S3["Amazon S3"]
    STS -->|"3. Imagen Docker (Lifecycle: 2 imgs)"| ECR["Amazon ECR"]
    STS -->|"4. IaC declarativa"| CFN["AWS CloudFormation / SAM"]
    CFN --> LAM["AWS Lambda (Container Image + Web Adapter)"]
    ECR --> LAM
    USER["Usuario"] -->|"HTTPS"| CF["Amazon CloudFront + Edge Guard"]
    CF -->|"X-Origin-Verify"| FURL["Lambda Function URL (directo = 403)"]
    FURL --> LAM
    LAM -->|"Logs 14d + Dashboard + 2 Alarmas"| CW["Amazon CloudWatch"]
    LAM -->|"Inferencia"| GROQ["Groq API (qwen/qwen3.8-27b)"]
    BUD["AWS Budgets (alerta > USD 0,01)"] -.->|"Monitoreo de costo"| CFN
```

## 6. Defensa en profundidad (USD 0,00 Always Free)

| Capa | Control | Costo mensual |
|---|---|---|
| Borde CDN | **Amazon CloudFront** (HTTPS obligatorio, HTTP/2+3, Shield Standard, `SecurityHeadersPolicy`) | USD 0 *(Always Free: 1 TB / 10M req)* |
| Edge Security Guard | **CloudFront Function** (`aws/cloudfront-edge-guard.js`): allowlist de rutas y métodos, bloqueo de scanners (`sqlmap`, `nikto`, `nuclei`, etc.), validación de `Content-Type` y tope de `16 KB` antes de invocar Lambda | USD 0 *(Always Free: 2M invocaciones)* |
| Anti-bypass de origen | Header secreto `X-Origin-Verify` validado en tiempo constante (`hmac.compare_digest`); acceso directo a Lambda devuelve `403` | USD 0 |
| Aplicación (FastAPI) | Rate limit por IP (`20 req/min`) + tope global (`60 req/min`), límite de payload (`413`), headers `CSP`/`HSTS`/`X-Frame-Options`, CORS acotado, `/docs` desactivado | USD 0 |
| RAG & LLM | Fallback conversacional estricto (saludos sí, temas ajenos prohibidos), defensa contra *prompt injection*, reintentos respetando `Retry-After` | USD 0 |
| Costos y Observabilidad | **ECR Lifecycle Policy** (últimas 2 imágenes), **CloudWatch Logs** retención 14 días, Dashboard + 2 Alarmas Always Free y **AWS Budgets** alerta USD 0,01 | USD 0 *(Always Free)* |

## 7. API HTTP y módulos

| Capa | Módulo | Responsabilidad |
|---|---|---|
| Config | `src/agents_mentor/config.py` | Variables de entorno validadas (`pydantic-settings`) |
| Dominio | `src/agents_mentor/domain/models.py` | Contratos tipados (`ChatRequest`, `ChatResponse`, `SessionInfo`) |
| Ingesta | `src/agents_mentor/ingestion/pipeline.py` | PDF -> chunks -> ChromaDB (idempotente) |
| Retrieval | `src/agents_mentor/retrieval/retriever.py` | Búsqueda híbrida (vectorial + BM25 + glosario y siglas ES→EN) |
| Memoria | `src/agents_mentor/memory/strategies.py` | 3 estrategias propias + `SessionStore` con cambio dinámico y limpieza |
| LLM | `src/agents_mentor/llm/clients.py` | Ollama / OpenAI-compat, retries con backoff y `Retry-After` |
| Servicio | `src/agents_mentor/services/chat.py` | Orquestación, reescritura de seguimientos, prompt RAG y fallback estricto |
| Storage | `src/agents_mentor/storage/vectorstore.py` | `FastEmbedder` ONNX y copia a `/tmp` en *cold start* de Lambda |
| API/UI | `src/agents_mentor/api/` | FastAPI, middlewares de seguridad, UI estática con Markdown seguro |
