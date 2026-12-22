# Opciones de despliegue con Docker

El proyecto incluye `Dockerfile` (para servidores o plataformas con contenedores) y `Dockerfile.lambda` (para AWS Lambda). En ambos casos el modelo de embeddings y los 10 PDF se indexan al construir la imagen, así el servicio arranca listo para responder.

Para entornos sin GPU, el código usa `LLM_PROVIDER=openai_compat` apuntando a un proveedor que sirva modelos open source (**Groq**, **GitHub Models** o **Google AI Studio**).

## AWS Serverless (recomendado)

Despliegue con **Amazon CloudFront**, **CloudFront Functions**, **AWS Lambda (Container Image)**, **AWS SAM** y **GitHub Actions OIDC**. Ver la guía paso a paso en [deploy_aws.md](deploy_aws.md).

## Fly.io

Usa el archivo `fly.toml` incluido:

```bash
fly launch --no-deploy --copy-config
fly secrets set OPENAI_COMPAT_API_KEY=<tu_key>
fly deploy
```

## Render

El repositorio incluye `render.yaml` listo para Blueprint:

1. Conectá el repositorio en Render y elegí **New → Blueprint**.
2. Cargá la variable secreta `OPENAI_COMPAT_API_KEY`.
3. Render construye el `Dockerfile`, configura `MEMORY_STRATEGY=vector` y chequea `/health`.

## Hugging Face Spaces (Docker)

1. Creá un Space nuevo con SDK **Docker**.
2. Subí el repositorio y en **Settings → Variables and secrets** definí:
   - Variables: `LLM_PROVIDER=openai_compat`, `OPENAI_COMPAT_BASE_URL=https://api.groq.com/openai/v1`, `LLM_MODEL=qwen/qwen3.8-27b`, `MEMORY_STRATEGY=vector` y `PORT=7860` (o `app_port: 8000` en el README del Space).
   - Secret: `OPENAI_COMPAT_API_KEY=<tu_key>`.

## Local con Docker Compose (Ollama + App)

```bash
cp .env.example .env
docker compose up --build
docker compose exec ollama ollama pull qwen2.5:3b
# Abrir http://localhost:8000
```

> Nota: las sesiones viven en memoria del contenedor activo. Para compartir historial entre múltiples instancias se recomienda usar Redis o DynamoDB.
