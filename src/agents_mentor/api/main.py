"""API FastAPI. La memoria vive en el proceso de la API (SessionStore), no en el LLM."""

import hmac
import logging
import time
from collections import deque
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles

from agents_mentor.config import Settings, get_settings
from agents_mentor.domain.models import ChatRequest, ChatResponse, SessionInfo
from agents_mentor.llm.clients import LLMError, build_llm
from agents_mentor.memory.strategies import (
    BufferMemory,
    SessionStore,
    SummaryMemory,
    VectorMemory,
    memory_collection_name,
)
from agents_mentor.retrieval.retriever import Retriever
from agents_mentor.services.chat import ChatService
from agents_mentor.storage.vectorstore import FastEmbedder, get_client, get_docs_collection

STATIC_DIR = Path(__file__).parent / "static"
log = logging.getLogger(__name__)


def _valid_session_id(session_id: str) -> bool:
    return bool(session_id) and len(session_id) <= 64 and session_id.replace("-", "").replace("_", "").isalnum()


def _client_ip(request: Request) -> str:
    # CloudFront sobreescribe CloudFront-Viewer-Address con la IP real del cliente (no falsificable)
    viewer = request.headers.get("cloudfront-viewer-address")
    if viewer:
        viewer = viewer.strip()
        if viewer.startswith("["):
            return viewer[1:].split("]", 1)[0]
        return viewer.rsplit(":", 1)[0]
    forwarded = request.headers.get("x-forwarded-for")
    if forwarded:
        # El proxy confiable agrega la IP real al final; tomar la última evita spoofing del primer valor
        return forwarded.split(",")[-1].strip()
    return request.client.host if request.client else "unknown"


class _RateLimiter:
    """Limitador por IP en ventana deslizante de 60s (acotado en memoria)."""

    WINDOW_S = 60.0
    MAX_KEYS = 2048

    def __init__(self, rpm: int):
        self.rpm = rpm
        self._hits: dict[str, deque[float]] = {}

    def allow(self, key: str) -> bool:
        if self.rpm <= 0:
            return True
        now = time.monotonic()
        if key not in self._hits and len(self._hits) >= self.MAX_KEYS:
            self._hits.pop(next(iter(self._hits)))
        bucket = self._hits.setdefault(key, deque())
        while bucket and now - bucket[0] > self.WINDOW_S:
            bucket.popleft()
        if len(bucket) >= self.rpm:
            return False
        bucket.append(now)
        return True


def build_service(settings: Settings, llm=None, embedder=None, client=None) -> ChatService:
    """Composición de dependencias (todo inyectable para tests)."""
    llm = llm or build_llm(settings)
    embedder = embedder or FastEmbedder(settings.embedding_model)
    client = client or get_client(settings)
    retriever = Retriever(get_docs_collection(client), embedder, settings.top_k, settings.min_relevance)

    def memory_factory(session_id: str, strategy: str):
        match strategy:
            case "summary":
                return SummaryMemory(llm, summarize_every=settings.memory_summary_every)
            case "vector":
                return VectorMemory(client, embedder, session_id, settings.memory_vector_k)
            case _:
                return BufferMemory(settings.memory_buffer_turns)

    def on_reset(session_id: str) -> None:
        try:
            client.delete_collection(memory_collection_name(session_id))
        except Exception:
            log.debug("Colección de memoria %s no existía al reiniciar", session_id)

    return ChatService(llm, retriever, SessionStore(memory_factory, settings.memory_strategy, on_reset=on_reset))


SECURITY_HEADERS = {
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "Referrer-Policy": "strict-origin-when-cross-origin",
    "Permissions-Policy": "camera=(), microphone=(), geolocation=()",
    "Strict-Transport-Security": "max-age=31536000; includeSubDomains",
    "Content-Security-Policy": (
        "default-src 'self'; script-src 'self'; style-src 'self'; "
        "img-src 'self' data:; connect-src 'self'; frame-ancestors 'none'; "
        "base-uri 'self'; form-action 'self'"
    ),
}


def create_app(settings: Settings | None = None, service: ChatService | None = None) -> FastAPI:
    settings = settings or get_settings()
    logging.basicConfig(level=settings.log_level, format="%(asctime)s %(levelname)s %(name)s: %(message)s")

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        app.state.service = service or build_service(settings)
        yield

    app = FastAPI(
        title="AI Agents Mentor",
        version="2.0.0",
        lifespan=lifespan,
        docs_url=None if settings.disable_docs else "/docs",
        redoc_url=None if settings.disable_docs else "/redoc",
        openapi_url=None if settings.disable_docs else "/openapi.json",
    )
    ip_limiter = _RateLimiter(settings.rate_limit_rpm)
    global_limiter = _RateLimiter(settings.global_rate_limit_rpm)
    origin_secret = settings.origin_verify_secret.get_secret_value()

    @app.middleware("http")
    async def security_middleware(request: Request, call_next):
        # Anti-bypass: cuando hay CloudFront delante, rechaza tráfico directo a Lambda (excepto /health interno)
        if origin_secret and request.url.path != "/health":
            supplied = request.headers.get("x-origin-verify", "")
            if not hmac.compare_digest(supplied, origin_secret):
                return JSONResponse(status_code=403, content={"detail": "Acceso directo no autorizado."})

        # Límite de tamaño de payload antes de parsear JSON
        if request.method in ("POST", "PUT", "PATCH"):
            cl = request.headers.get("content-length")
            if cl is not None:
                try:
                    if int(cl) > settings.max_body_bytes:
                        return JSONResponse(status_code=413, content={"detail": "Solicitud demasiado grande."})
                except ValueError:
                    return JSONResponse(status_code=400, content={"detail": "Content-Length inválido."})
            if len(await request.body()) > settings.max_body_bytes:
                return JSONResponse(status_code=413, content={"detail": "Solicitud demasiado grande."})

        response = await call_next(request)
        for k, v in SECURITY_HEADERS.items():
            response.headers.setdefault(k, v)
        return response

    app.add_middleware(
        CORSMiddleware,
        allow_origins=[o.strip() for o in settings.cors_origins.split(",")],
        allow_methods=["GET", "POST", "DELETE"],
        allow_headers=["*"],
    )

    @app.exception_handler(LLMError)
    async def llm_error_handler(_: Request, exc: LLMError):
        log.error("LLMError: %s", exc)
        return JSONResponse(status_code=502, content={"detail": "El modelo de lenguaje no está disponible. Reintentá en unos instantes."})

    @app.get("/health")
    async def health():
        return {"status": "ok", "model": settings.llm_model, "memory_strategy": settings.memory_strategy}

    def _enforce_rate_limit(request: Request) -> None:
        if not ip_limiter.allow(_client_ip(request)) or not global_limiter.allow("global"):
            raise HTTPException(
                status_code=429,
                detail="Demasiadas consultas seguidas. Esperá unos segundos e intentá de nuevo.",
            )

    @app.post("/chat", response_model=ChatResponse)
    async def chat(req: ChatRequest, request: Request):
        _enforce_rate_limit(request)
        return await request.app.state.service.chat(req.session_id, req.message, req.memory_strategy)

    @app.get("/sessions/{session_id}", response_model=SessionInfo)
    async def get_session(session_id: str, request: Request):
        _enforce_rate_limit(request)
        if not _valid_session_id(session_id):
            raise HTTPException(status_code=422, detail="session_id inválido")
        strat, turns = request.app.state.service.sessions.info(session_id)
        return SessionInfo(session_id=session_id, memory_strategy=strat, turns=turns)

    @app.delete("/sessions/{session_id}", status_code=204)
    async def reset_session(session_id: str, request: Request):
        _enforce_rate_limit(request)
        if not _valid_session_id(session_id):
            raise HTTPException(status_code=422, detail="session_id inválido")
        request.app.state.service.sessions.reset(session_id)

    if STATIC_DIR.exists():
        app.mount("/", StaticFiles(directory=STATIC_DIR, html=True), name="ui")
    return app


def app_factory() -> FastAPI:
    return create_app()
