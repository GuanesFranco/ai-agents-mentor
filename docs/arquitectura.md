# Arquitectura — AI Agents Mentor

## 1. Flujo general de la aplicación

```mermaid
flowchart LR
    U["Usuario (navegador)"] -->|"1. HTTPS"| CF["AWS WAF + CloudFront + Edge Guard"]
    CF -->|"Escaneo / ruta o método inválido / >16 KB"| BLK["Bloqueo en el borde (403/404/405/413)"]
    CF -->|"2. Ruta válida + X-Origin-Verify"| API["FastAPI en AWS Lambda"]
    API -->|"3. Valida origen + Rate limit"| SVC["ChatService"]
    SVC --> MEM[("Memoria por sesión (vector / buffer / summary)")]
    SVC --> RET["Buscador híbrido"]
    RET --> CH[("ChromaDB (332 fragmentos + embeddings ONNX)")]
    RET -->|"Sin resultados"| FB["Fallback conversacional estricto"]
    RET -->|"Top-5 fragmentos"| LLM["LLM open source (Ollama / Groq)"]
    FB --> LLM
    subgraph Offline ["Ingesta (offline / build time)"]
      PDF["10 guías oficiales"] --> ING["Limpieza, cortes y embeddings"] --> CH
    end
```

## 2. Secuencia de una consulta

```mermaid
sequenceDiagram
    participant C as Cliente
    participant E as CloudFront Edge Guard
    participant A as API (FastAPI / Lambda)
    participant S as ChatService
    participant M as Memoria
    participant R as Buscador
    participant L as LLM
    C->>E: POST /chat {session_id, message, memory_strategy?}
    E->>E: Valida ruta, método, Content-Type, <=16KB y User-Agent
    E->>A: Reenvía con header secreto X-Origin-Verify
    A->>A: Valida X-Origin-Verify, rate limit y Pydantic
    A->>S: chat(session_id, message, memory_strategy)
    S->>M: context(message)
    M-->>S: historial según la estrategia elegida
    S->>S: Enriquecimiento si es pregunta de seguimiento corta
    S->>R: search(query)
    R-->>S: top-5 fragmentos con score
    alt sin fragmentos sobre el umbral (0.25)
        S->>L: [FALLBACK_SYSTEM_PROMPT + últimos turnos + mensaje]
        L-->>S: saludo natural o rechazo fuera de tema
    else con contexto documental
        S->>L: [SYSTEM_PROMPT + historial + CONTEXTO + pregunta]
        L-->>S: respuesta con citas, tokens y latencia
    end
    S->>M: add_turn(pregunta original, respuesta)
    S-->>A: ChatResponse (respuesta, fuentes y métricas)
    A-->>C: 200 JSON con headers de seguridad
```

## 3. Búsqueda híbrida (español sobre guías en inglés)

```mermaid
flowchart TD
    Q["Pregunta en español"] --> ACR["Expansión de siglas (MCP, SKILL.md, AGENTS.md, OWASP...)"]
    ACR --> E["Embedding multilingüe (ONNX)"] --> V["Similitud coseno contra 332 fragmentos"]
    ACR --> T["Tokenización + glosario ES a EN"] --> B["BM25"]
    V --> F["Fusión: 70% vectorial + 30% léxico (con filtro semántico)"]
    B --> F
    F --> K["Top-5"] --> Th{"¿score >= 0.25?"}
    Th -->|sí| CTX["Contexto documental para el LLM"]
    Th -->|no| FB["Fallback conversacional estricto"]
```

## 4. Estrategias de memoria (hechas a mano en Python)

```mermaid
flowchart LR
    subgraph Buffer ["Buffer"]
      b1["Últimos N turnos literales"]
    end
    subgraph Summary ["Summary"]
      s1["Resumen incremental con LLM"] --- s2["Últimos turnos literales"]
    end
    subgraph Vector ["Vector (por defecto)"]
      v1["Cada turno se embebe en Chroma"] --> v2["Trae los turnos más parecidos + el último"]
    end
```

## 5. Infraestructura y CI/CD en AWS

```mermaid
flowchart TD
    GH["GitHub Actions (deploy-aws.yml)"] -->|"1. Token OIDC (sin llaves fijas)"| STS["AWS IAM + STS (Rol temporal)"]
    STS -->|"2. Template SAM"| S3["Amazon S3"]
    STS -->|"3. Imagen Docker (Lifecycle: últimas 2)"| ECR["Amazon ECR"]
    STS -->|"4. Infraestructura como código"| CFN["AWS CloudFormation / SAM"]
    CFN --> LAM["AWS Lambda (Container Image + Web Adapter)"]
    ECR --> LAM
    USER["Usuario"] -->|"HTTPS"| CF["AWS WAF + CloudFront + Edge Guard"]
    CF -->|"X-Origin-Verify"| FURL["Lambda Function URL (directo = 403)"]
    FURL --> LAM
    LAM -->|"Logs (14 días) + Dashboard + Alarmas"| CW["Amazon CloudWatch"]
    LAM -->|"Llamada al modelo"| GROQ["Groq API (qwen/qwen3.8-27b)"]
```

## 6. Seguridad por capas

| Capa | Qué usamos | Qué protege |
|---|---|---|
| Perímetro WAF | **AWS WAFv2** (`aws/waf-web-acl.json`) | Rate limit distribuido por IP en el borde (100 req / 5 min), lista de IPs/botnets de Amazon (`AmazonIpReputationList`) y reglas OWASP (`CommonRuleSet`, `KnownBadInputsRuleSet`) |
| Borde CDN | **Amazon CloudFront** + `SecurityHeadersPolicy` | HTTPS obligatorio, distribución global y ocultamiento del origen |
| Guardia en el borde | **CloudFront Function** (`aws/cloudfront-edge-guard.js`) | Deja pasar solo rutas y métodos válidos, corta scanners (`/.env`, `/wp-admin`, `/docs`, `sqlmap`, `nikto`, `nuclei`), valida `Content-Type` y bloquea cargas mayores a 16 KB antes de tocar Lambda |
| Anti-bypass | Header secreto `X-Origin-Verify` validado con `hmac.compare_digest` | Rechaza con `403` cualquier pedido directo a la URL de Lambda |
| API (FastAPI) | `src/agents_mentor/api/main.py` | Rate limit por IP real (`CloudFront-Viewer-Address`, `20/min`) y global (`60/min`) en `/chat` y `/sessions`, tope `max_sessions=256`, límite de tamaño (`413`), headers `CSP`/`HSTS`/`X-Frame-Options`, CORS acotado y `/docs` oculto |
| Chat y LLM | `src/agents_mentor/services/chat.py` y `clients.py` | Fallback estricto para saludos vs. temas ajenos, protección contra *prompt injection* y reintentos respetando `Retry-After` |
| Observabilidad | **CloudWatch** + **ECR Lifecycle** | Dashboard de tráfico/latencia/errores, 2 alarmas, logs retenidos 14 días (sin guardar prompts privados) y limpieza automática de imágenes viejas |

## 7. Mapa de módulos

| Capa | Archivo / Carpeta | Responsabilidad |
|---|---|---|
| Configuración | `src/agents_mentor/config.py` | Variables de entorno validadas con `pydantic-settings` |
| Contratos | `src/agents_mentor/domain/models.py` | Modelos Pydantic (`ChatRequest`, `ChatResponse`, `SessionInfo`) |
| Ingesta | `src/agents_mentor/ingestion/pipeline.py` | Lectura de PDF, limpieza, cortes y guardado en ChromaDB |
| Búsqueda | `src/agents_mentor/retrieval/retriever.py` | Búsqueda híbrida (vectorial + BM25 + glosario y siglas) |
| Memoria | `src/agents_mentor/memory/strategies.py` | Las 3 estrategias propias y el `SessionStore` |
| LLM | `src/agents_mentor/llm/clients.py` | Clientes Ollama y OpenAI-compatible con reintentos |
| Servicio | `src/agents_mentor/services/chat.py` | Orquestación de cada turno, seguimiento y prompts |
| Almacenamiento | `src/agents_mentor/storage/vectorstore.py` | Embeddings ONNX y copia del índice a `/tmp` en Lambda |
| API y UI | `src/agents_mentor/api/` | Endpoints FastAPI, middlewares de seguridad y frontend estático |
