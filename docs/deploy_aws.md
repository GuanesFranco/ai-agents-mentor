# Despliegue serverless en AWS

Esta guía explica cómo está desplegado **AI Agents Mentor** en **AWS (`us-east-2`)** usando **Amazon CloudFront**, **AWS Lambda (Container Image)**, **AWS SAM** y **GitHub Actions con OIDC**.

---

## 1. Arquitectura en AWS

En lugar de mantener un servidor prendido todo el día, la aplicación corre como imagen Docker en **AWS Lambda** con **AWS Lambda Web Adapter**, detrás de **Amazon CloudFront**.

```mermaid
flowchart LR
    U["Usuario"] -->|"HTTPS"| CF["Amazon CloudFront + Edge Guard"]
    CF -->|"X-Origin-Verify"| FURL["Lambda Function URL"]
    FURL --> LWA["AWS Lambda Web Adapter (puerto 8000)"]
    LWA --> API["FastAPI + UI web"]
    API --> CH[("ChromaDB copiado a /tmp en cold start")]
    API --> LLM["API Open Source (Groq)"]
```

### Cómo resolvemos el disco de solo lectura en Lambda
En AWS Lambda `/app` es de solo lectura y solo `/tmp` admite escritura. El archivo `Dockerfile.lambda` descarga el modelo ONNX (`fastembed`) e indexa los 10 PDF (~5.5 MB) durante el build de la imagen. En cada *cold start*, `resolve_chroma_dir()` (`src/agents_mentor/storage/vectorstore.py`) copia esos ~5.5 MB a `/tmp/agents_chroma` una sola vez, y las siguientes consultas reutilizan esa carpeta sin demora.

---

## 2. Proveedores LLM compatibles con OpenAI

Como Lambda corre en CPU, el modelo de lenguaje se conecta vía `LLM_PROVIDER=openai_compat`:

| Proveedor | `OPENAI_COMPAT_BASE_URL` | `LLM_MODEL` sugerido |
|---|---|---|
| **Groq** | `https://api.groq.com/openai/v1` | `qwen/qwen3.8-27b` |
| **GitHub Models** | `https://models.inference.ai.azure.com` | `Meta-Llama-3.1-8B-Instruct` |
| **Google AI Studio** | `https://generativelanguage.googleapis.com/v1beta/openai` | `gemma-3-27b-it` |

---

## 3. Despliegue manual con AWS SAM CLI

Requisitos locales: Docker corriendo, [AWS CLI v2](https://aws.amazon.com/cli/) y [AWS SAM CLI](https://docs.aws.amazon.com/serverless-application-model/latest/developerguide/install-sam-cli.html).

Desde la carpeta raíz `ai-agents-mentor`:

```bash
# 1. Construye la imagen Docker (Dockerfile.lambda) con los PDF ya indexados
sam build

# 2. Despliega ECR, Lambda, rol IAM y Function URL
sam deploy --guided --resolve-image-repos
```

Parámetros principales:
- `Stack Name`: `iam-knowledge-bot`
- `AWS Region`: `us-east-2`
- `LlmModel`: `qwen/qwen3.8-27b`
- `OpenAiCompatBaseUrl`: `https://api.groq.com/openai/v1`
- `OpenAiCompatApiKey`: API key del proveedor (`NoEcho: true`)
- `OriginVerifySecret`: secreto compartido con CloudFront (`NoEcho: true`)
- `MemoryStrategy`: `vector`

---

## 4. CI/CD sin llaves fijas (GitHub Actions + OIDC)

El workflow [deploy-aws.yml](../.github/workflows/deploy-aws.yml) despliega desde GitHub Actions sin guardar `AWS_ACCESS_KEY_ID` ni `AWS_SECRET_ACCESS_KEY`. GitHub presenta un token JWT firmado (**OIDC**) a **AWS STS**, que entrega credenciales temporales asumiendo el rol definido en [`aws/oidc-github-role.yaml`](../aws/oidc-github-role.yaml).

Pasos iniciales (una sola vez):
1. Desplegar el stack de OIDC en CloudFormation (`us-east-2`):
   ```bash
   aws cloudformation deploy \
     --template-file aws/oidc-github-role.yaml \
     --stack-name iam-knowledge-bot-oidc \
     --capabilities CAPABILITY_NAMED_IAM \
     --region us-east-2
   ```
2. Copiar el output `DeployRoleArn`.
3. En GitHub (**Settings → Secrets and variables → Actions**), cargar:
   - `AWS_DEPLOY_ROLE_ARN`
   - `OPENAI_COMPAT_API_KEY`
   - `ORIGIN_VERIFY_SECRET`
4. Ejecutar **Actions → Deploy AWS Lambda (OIDC) → Run workflow**. Al terminar, el propio workflow verifica que el acceso directo a Lambda devuelva `403` y que CloudFront responda `200` en `/health`, `/` y `POST /chat`.

---

## 5. Seguridad y observabilidad en producción

- **AWS WAFv2 (`aws/waf-web-acl.json`):** Web ACL sobre CloudFront con rate limit distribuido por IP (100 req / 5 min), lista de reputación de IPs/botnets de Amazon (`AmazonIpReputationList`) y reglas administradas OWASP (`CommonRuleSet` y `KnownBadInputsRuleSet`).
- **Amazon CloudFront + Edge Guard (`aws/cloudfront-edge-guard.js`):** una CloudFront Function en `viewer-request` filtra rutas inválidas (`/.env`, `/wp-admin`, `/docs`), métodos no permitidos (`405`), scanners conocidos (`403`), `Content-Type` incorrecto (`415`) y cargas mayores a 16 KB (`413`) antes de llegar a Lambda.
- **Anti-bypass del origen:** CloudFront inyecta `X-Origin-Verify`. FastAPI lo compara en tiempo constante (`hmac.compare_digest`) y rechaza con `403` cualquier pedido directo a `*.lambda-url.*.on.aws`.
- **Protección en la API:** límite por IP real (`CloudFront-Viewer-Address`, `RATE_LIMIT_RPM=20`) y global (`GLOBAL_RATE_LIMIT_RPM=60`) en `/chat` y `/sessions`, tope de sesiones en memoria (`max_sessions=256`), headers `CSP`, `HSTS`, `X-Frame-Options: DENY`, CORS restringido al dominio público y `/docs` oculto (`DISABLE_DOCS=true`).
- **Monitoreo y mantenimiento:** CloudWatch Logs con retención a 14 días, dashboard de métricas (`iam-knowledge-bot-observability`), 2 alarmas de errores/tráfico y política de ciclo de vida en ECR conservando las últimas 2 imágenes.

---

## 6. Cómo eliminar el stack

```bash
sam delete --stack-name iam-knowledge-bot
```

Después se puede eliminar el repositorio en **Amazon ECR** y la distribución en **CloudFront** si ya no se van a usar.
