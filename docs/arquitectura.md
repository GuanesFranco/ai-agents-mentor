# Arquitectura

## Visión general

```mermaid
flowchart LR
    U["Usuario"] -->|HTTPS| CF["Amazon CloudFront + Edge Guard (USD 0)"]
    CF -->|"X-Origin-Verify"| API["FastAPI + UI web (AWS Lambda)"]
    API --> SVC["ChatService"]
    SVC --> MEM[("Memoria por sesión (buffer / summary / vector)")]
    SVC --> RET["Retriever híbrido"]
    RET --> CH[("ChromaDB (chunks + embeddings)")]
    SVC --> LLM["LLM open source (Ollama / API compatible)"]
    subgraph Offline ["Pipeline de ingesta (offline)"]
      PDF["10 guías oficiales de Agentes IA"] --> ING["Ingesta: limpieza, chunking, embeddings"] --> CH
    end
```

## Defensa en profundidad en AWS (USD 0,00 Always Free)

| Capa | Control | Costo mensual |
|---|---|---|
| Borde CDN | **Amazon CloudFront** (HTTPS obligatorio, HTTP/2+3, Shield Standard, `SecurityHeadersPolicy`) | USD 0 (Always Free: 1 TB / 10M req) |
| Edge Security Guard | **CloudFront Function** (`aws/cloudfront-edge-guard.js`): allowlist de rutas y métodos, bloqueo de scanners (`sqlmap`, `nikto`, `nuclei`, etc.), validación de `Content-Type` y tope de `16 KB` antes de invocar Lambda | USD 0 (Always Free: 2M invocaciones) |
| Anti-bypass de origen | Header secreto `X-Origin-Verify` validado en tiempo constante (`hmac.compare_digest`); acceso directo a Lambda devuelve `403` | USD 0 |
| Aplicación (FastAPI) | Rate limit por IP (`20 req/min`) + tope global (`60 req/min`), límite de payload (`413`), headers `CSP`/`HSTS`/`X-Frame-Options`, CORS acotado, `/docs` desactivado | USD 0 |
| RAG & LLM | Rechazo off-topic antes del LLM (USD 0 tokens), defensa contra *prompt injection*, reintentos respetando `Retry-After` | USD 0 |
| Costos y Observabilidad | **ECR Lifecycle Policy** (últimas 2 imágenes), **CloudWatch Logs** retención 14 días, Dashboard + 2 Alarmas Always Free y **AWS Budgets** alerta USD 0 | USD 0 (Always Free) |

## Flujo de un turno (secuencia)

```mermaid
sequenceDiagram
    participant C as Cliente
    participant A as API (FastAPI)
    participant S as ChatService
    participant M as Memoria
    participant R as Retriever
    participant L as LLM
    C->>A: POST /chat {session_id, message, memory_strategy?}
    A->>A: Validación Pydantic
    A->>S: chat(session_id, message, memory_strategy)
    S->>M: context(message)
    M-->>S: historial (según estrategia)
    S->>S: Reescribe consulta si es seguimiento corto
    S->>R: search(query)
    R-->>S: top-k chunks con score
    alt sin chunks sobre el umbral
        S-->>A: respuesta "no encontré" (sin llamar al LLM)
    else hay contexto
        S->>L: [system + historial + CONTEXTO + pregunta]
        L-->>S: respuesta + tokens + latencia
        S->>M: add_turn(pregunta original, respuesta)
        S-->>A: ChatResponse (answer, sources, métricas)
    end
    A-->>C: 200 JSON
```

## Recuperación híbrida

```mermaid
flowchart TD
    Q["Pregunta ES"] --> E["Embedding multilingüe"] --> V["Similitud coseno vs. todos los chunks"]
    Q --> T["Tokenización + glosario ES a EN"] --> B["BM25"]
    V --> F["Fusión: 0.7 vec + 0.3 léxico (gate semántico)"]
    B --> F
    F --> K["Top-k"] --> Th{"¿score >= umbral?"}
    Th -->|sí| CTX["Contexto para el LLM"]
    Th -->|no| NO["Respuesta de rechazo off-topic"]
```

## Estrategias de memoria

```mermaid
flowchart LR
    subgraph Buffer ["Buffer"]
      b1["Últimos N turnos literales"]
    end
    subgraph Summary ["Summary"]
      s1["Resumen incremental vía LLM"] --- s2["Últimos turnos literales"]
    end
    subgraph Vector ["Vector"]
      v1["Cada turno embebido en Chroma"] --> v2["Top-k turnos similares + último turno"]
    end
```

## API HTTP

| Método | Ruta | Descripción |
|---|---|---|
| `GET` | `/health` | Estado del servicio, modelo y estrategia por defecto |
| `POST` | `/chat` | Envía un mensaje con `session_id`, `message` y `memory_strategy` opcional (`buffer` / `summary` / `vector`) |
| `GET` | `/sessions/{session_id}` | Devuelve estrategia activa y cantidad de turnos de la sesión |
| `DELETE` | `/sessions/{session_id}` | Limpia la memoria de la sesión (incluida su colección vectorial en ChromaDB) |
| `GET` | `/` | Interfaz web estilo ChatGPT |

## Componentes

| Capa | Módulo | Responsabilidad |
|---|---|---|
| Config | `config.py` | Variables de entorno validadas |
| Dominio | `domain/models.py` | Contratos tipados (`ChatRequest`, `ChatResponse`, `SessionInfo`) |
| Ingesta | `ingestion/pipeline.py` | PDF -> chunks -> Chroma (idempotente) |
| Retrieval | `retrieval/retriever.py` | Búsqueda híbrida (vectorial + BM25 + glosario ES->EN) con umbral |
| Memoria | `memory/strategies.py` | 3 estrategias propias + `SessionStore` con cambio dinámico y limpieza |
| LLM | `llm/clients.py` | Ollama / OpenAI-compat, retries con backoff exponencial |
| Servicio | `services/chat.py` | Orquestación, reescritura de seguimientos y prompt |
| API/UI | `api/` | FastAPI, CORS, manejo de errores, UI estática con Markdown seguro |
