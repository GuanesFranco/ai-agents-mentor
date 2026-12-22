# Deploy serverless en AWS (\$0 Free Tier)

Esta guía te permite **aprender AWS en la práctica gastando \$0.00 reales**, desplegando la API FastAPI + UI web + ChromaDB en **AWS Lambda (Container Image)** con **AWS SAM** y **Function URL**.

---

## 1. Cómo funciona AWS gratis (sin sorpresas en la tarjeta)

- **AWS Free Account Plan (vigente desde julio 2025):** las cuentas nuevas pueden elegir el **Free Account Plan** al registrarse. Otorga **\$100 USD en créditos iniciales** (más hasta **\$100 adicionales** completando 5 tareas guiadas: EC2, RDS, Lambda, Bedrock y AWS Budgets) durante un máximo de **6 meses**, y **bloquea/detiene el uso al agotar los créditos sin generar cargos**.
- **Always Free Tier de AWS Lambda:** incluso fuera de los créditos iniciales, Lambda incluye **1 millón de requests/mes** y **400.000 GB-s/mes** gratis de forma permanente (suficiente para un portfolio/demo).
- **Aclaración sobre el GitHub Student Developer Pack:** el pack **no incluye créditos directos de facturación en AWS** (ofrece *AWS Educate* con laboratorios y entrenamiento guiado, y por otro lado **\$100 USD en Microsoft Azure for Students**).

### Paso 0 obligatorio de FinOps (antes de desplegar)

1. Entrá a **AWS Console → Billing and Cost Management → Budgets**.
2. Creá un **Zero spend budget** (alerta por email si el gasto supera **\$0.01 USD**).
3. En **IAM**, activá **MFA** en tu usuario root y trabajá con un usuario IAM o rol temporal (nunca access keys embebidas en código).

---

## 2. Arquitectura elegida: ECR + Lambda Container + Web Adapter

Elegimos **AWS Lambda con imagen Docker y Function URL** en lugar de EC2, ECS/Fargate o App Runner porque **escala a cero** cuando nadie usa el bot: no pagás servidores 24/7, no pagás Load Balancer (ALB) ni API Gateway.

```mermaid
flowchart LR
    U["Usuario (navegador / curl)"] -->|HTTPS| FURL["Lambda Function URL"]
    FURL --> LWA["AWS Lambda Web Adapter (puerto 8000)"]
    LWA --> API["FastAPI + UI web"]
    API --> MEM[("Memoria propia (RAM / /tmp)")]
    API --> CH[("ChromaDB copiado a /tmp en cold start")]
    API --> LLM["API Open Source compatible con OpenAI"]
```

**Detalle clave de ingeniería (filesystem de solo lectura):**
En AWS Lambda `/app` es de solo lectura y solo `/tmp` admite escritura. El `Dockerfile.lambda` pre-descarga el modelo ONNX (`fastembed`) e indexa los 10 PDF (~5.5 MB en `data/chroma`) en *build time*. Al iniciar un *cold start*, `resolve_chroma_dir()` en `src/agents_mentor/storage/vectorstore.py` copia esos ~5.5 MB a `/tmp/agents_chroma` una sola vez; las invocaciones *warm* reutilizan ese directorio sin pisar la memoria vectorial activa.

> **Nota sobre costos menores:** Amazon ECR cobra fracciones de centavo por GB/mes si superás el tier gratuito de almacenamiento privado (500 MB/mes durante el primer año en cuentas legacy o cubierto por tus créditos en el Free Account Plan). Podés borrar la imagen y el stack cuando termines tus pruebas (sección 6).

---

## 3. 3 opciones gratuitas (\$0) para el LLM open source

Como Lambda no tiene GPU, conectá cualquiera de estos endpoints compatibles con OpenAI desde las cuentas que ya tenés:

| Proveedor | `OPENAI_COMPAT_BASE_URL` | `LLM_MODEL` sugerido | Cómo obtener la key gratis |
|---|---|---|---|
| **Groq** | `https://api.groq.com/openai/v1` | `qwen/qwen3.8-27b` | console.groq.com → API Keys (muy rápida) |
| **GitHub Models** | `https://models.inference.ai.azure.com` | `Meta-Llama-3.1-8B-Instruct` | GitHub Settings → Developer settings → Fine-grained PAT con permiso `models:read` (incluido en tu cuenta GitHub) |
| **Google AI Studio** | `https://generativelanguage.googleapis.com/v1beta/openai` | `gemma-3-27b-it` | aistudio.google.com → API Key (usa el modelo open source **Gemma 3**) |

---

## 4. Despliegue paso a paso con AWS SAM CLI

Requisitos locales:
- Docker Desktop abierto y corriendo.
- [AWS CLI v2](https://aws.amazon.com/cli/) configurado (`aws configure`).
- [AWS SAM CLI](https://docs.aws.amazon.com/serverless-application-model/latest/developerguide/install-sam-cli.html) instalado.

Desde la carpeta raíz `ai-agents-mentor`:

```bash
# 1. Construye la imagen Docker (Dockerfile.lambda) con el índice RAG embebido
sam build

# 2. Despliega ECR + Lambda + IAM Role + Function URL (guía interactiva la primera vez)
sam deploy --guided --resolve-image-repos
```

Durante `sam deploy --guided` respondé:
- `Stack Name`: `iam-knowledge-bot`
- `AWS Region`: `us-east-1`
- `LlmModel`: ej. `qwen/qwen3.8-27b` (o `Meta-Llama-3.1-8B-Instruct` / `gemma-3-27b-it`)
- `OpenAiCompatBaseUrl`: URL de la tabla anterior
- `OpenAiCompatApiKey`: tu API key o token (queda oculto en pantalla, `NoEcho: true`)
- `MemoryStrategy`: `vector`
- Confirmá creación de roles IAM (`CAPABILITY_IAM`).

Al finalizar, SAM imprime `BotUrl` (`https://<id>.lambda-url.us-east-1.on.aws/`). Abrila en el navegador para usar la UI estilo ChatGPT.

---

## 5. CI/CD sin llaves estáticas (GitHub Actions + OIDC + AWS IAM)

El workflow [deploy-aws.yml](../.github/workflows/deploy-aws.yml) se dispara manualmente (`workflow_dispatch`) y aplica en la propia infraestructura los conceptos de **OpenID Connect** y **tokens de sesión de corta duración** de la base de conocimiento:

- No guarda `AWS_ACCESS_KEY_ID` ni `AWS_SECRET_ACCESS_KEY` en GitHub.
- GitHub Actions presenta un JWT firmado (**OIDC**) a **AWS STS**, que emite credenciales temporales asumiendo el rol de `AWS_DEPLOY_ROLE_ARN`.

Configuración en AWS IAM en **1 clic con CloudFormation** (una sola vez):
1. Entrá a **AWS Console → CloudFormation** (región seleccionada del proyecto, p. ej. `us-east-2`).
2. Elegí **Create stack → With new resources (standard) → Upload a template file** y subí [`aws/oidc-github-role.yaml`](../aws/oidc-github-role.yaml) *(o ejecutá `aws cloudformation deploy --template-file aws/oidc-github-role.yaml --stack-name iam-knowledge-bot-oidc --capabilities CAPABILITY_NAMED_IAM --region us-east-2`)*.
3. Confirmá el checkbox de creación de recursos IAM (`CAPABILITY_NAMED_IAM`) y hacé clic en **Submit**.
4. Cuando termine (`CREATE_COMPLETE`), abrí la pestaña **Outputs** y copiá **`DeployRoleArn`**.
5. En GitHub (**Settings → Secrets and variables → Actions**), cargá dos secretos:
   - `AWS_DEPLOY_ROLE_ARN`: ARN copiado del paso anterior.
   - `OPENAI_COMPAT_API_KEY`: API key del proveedor LLM (p. ej. Groq `gsk_...`).
6. Ejecutá el workflow desde **Actions → Deploy AWS Lambda (OIDC) → Run workflow**. Al finalizar, la pestaña Summary muestra la URL pública verificada (`/health`, `/` y `POST /chat`).

> **Nota técnica sobre GitHub OIDC (`sub`):** GitHub puede emitir el claim `sub` con IDs inmutables (`repo:<owner>@<ownerId>/<repo>@<repoId>:ref:refs/heads/main`). La *trust policy* de `aws/oidc-github-role.yaml` contempla ambos formatos usando `StringLike`.
>
> **Blindaje en capas y garantía de USD 0,00 (Always Free):**
> - **Borde CDN + DDoS:** Amazon CloudFront (`Always Free`: 1 TB / 10M req/mes, HTTP/2+3, HTTPS obligatorio, `SecurityHeadersPolicy` y AWS Shield Standard) delante de la Lambda Function URL.
> - **Edge Security Guard (mini-WAF gratuito):** CloudFront Function [`aws/cloudfront-edge-guard.js`](../aws/cloudfront-edge-guard.js) (`Always Free`: 2M invocaciones/mes) que bloquea en el borde de AWS rutas desconocidas (`/.env`, `/wp-admin`, `/docs`), métodos no permitidos (`405`), scanners automatizados (`403`) y payloads mayores a 16 KB (`413`) **sin despertar a Lambda ni consumir cuota del LLM**.
> - **Anti-bypass del origen:** CloudFront inyecta el header secreto `X-Origin-Verify`; FastAPI lo valida en tiempo constante (`hmac.compare_digest`) y bloquea con `403` cualquier request directa a `*.lambda-url.*.on.aws`.
> - **Protección de aplicación:** *rate limiter* por IP (`RATE_LIMIT_RPM=20`) + tope global (`GLOBAL_RATE_LIMIT_RPM=60`), límite de payload (`16 KB` → `413`), headers de seguridad (`CSP`, `HSTS`, `X-Frame-Options: DENY`, `X-Content-Type-Options: nosniff`), CORS restringido al dominio público y `/docs` desactivado en producción (`DISABLE_DOCS=true`).
> - **Control de costos y observabilidad (USD 0):** ECR Lifecycle Policy (conserva solo las últimas 2 imágenes), retención de CloudWatch Logs a 14 días, Dashboard (`iam-knowledge-bot-observability`) + 2 Alarmas Always Free y alerta de **AWS Budgets** por gasto mayor a USD 0,01.

---

## 6. Cómo eliminar todo (consumo \$0 garantizado)

Cuando termines de practicar o presentar la demo:

```bash
sam delete --stack-name iam-knowledge-bot
```

Luego verificá en **Amazon ECR → Repositories** y eliminá el repositorio creado por SAM si quedó con imágenes almacenadas.

> **Limitación conocida en Lambda:** las sesiones conversacionales viven en memoria/disco temporal (`/tmp`) del *container* activo. Si Lambda recicla el contenedor por inactividad, la conversación arranca limpia. Para persistir historial multi-instancia se recomienda **Amazon DynamoDB** (también con Always Free Tier de 25 GB).
