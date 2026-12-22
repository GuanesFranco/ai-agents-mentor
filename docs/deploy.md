# Deploy web y local con Docker

El bot se despliega con Docker. El `Dockerfile` (y `Dockerfile.lambda` para AWS) pre-descarga el modelo de embeddings en `/app/.cache` e indexa los PDF **en build time**, por lo que el contenedor arranca listo para responder.

Como las plataformas gratuitas no incluyen GPU, en la nube se usa el mismo código con un proveedor que sirve **modelos open source** vía API compatible con OpenAI (**Groq**, **GitHub Models** o **Google AI Studio** con Gemma 3).

## Opción recomendada para aprender cloud (\$0): AWS Lambda + SAM + OIDC

Despliegue serverless con imagen Docker en **AWS Lambda Function URL** + **AWS Lambda Web Adapter** + **AWS SAM** (`template.yaml`) + CI/CD keyless con **GitHub Actions OIDC** (`.github/workflows/deploy-aws.yml`).

Seguí la guía completa paso a paso en [deploy_aws.md](deploy_aws.md).

## Opción 1 — Fly.io

Usa el archivo `fly.toml` incluido:

```bash
fly launch --no-deploy --copy-config
fly secrets set OPENAI_COMPAT_API_KEY=<tu_key>
fly deploy
```

## Opción 2 — Render (Blueprint)

El repositorio incluye `render.yaml` listo para despliegue Docker en plan gratuito:

1. Conectá el repositorio en Render y elegí **New -> Blueprint**.
2. Cargá la variable secreta `OPENAI_COMPAT_API_KEY` (marcada con `sync: false`).
3. Render construye el `Dockerfile`, configura `MEMORY_STRATEGY=vector` y verifica `/health`.

## Opción 3 — Hugging Face Spaces (Docker)

1. Creá un Space nuevo con SDK **Docker** (hardware CPU Basic gratuito).
2. Subí el repositorio y en **Settings -> Variables and secrets** definí:
   - Variables: `LLM_PROVIDER=openai_compat`, `OPENAI_COMPAT_BASE_URL=https://api.groq.com/openai/v1`, `LLM_MODEL=qwen/qwen3.8-27b`, `MEMORY_STRATEGY=vector`, `PORT=7860` (si el Space espera el puerto 7860, ajustá `CMD` en el Space o `app_port: 8000` en el frontmatter del README del Space).
   - Secret: `OPENAI_COMPAT_API_KEY=<tu_key>`.

## Local con Docker Compose (Ollama + Bot)

```bash
cp .env.example .env                 # opcional; compose ya trae defaults
docker compose up --build
docker compose exec ollama ollama pull qwen2.5:3b
# abrir http://localhost:8000
```

> Nota: las sesiones viven en memoria del proceso. Con `min_machines_running = 0` (o en planes gratuitos con sleep / Lambda cold start) se reinician al suspender el contenedor; para persistir sesiones multi-réplica se recomienda Redis o DynamoDB.
