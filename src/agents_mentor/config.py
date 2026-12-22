"""Configuración central, validada al inicio desde variables de entorno / .env."""

from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

ROOT_DIR = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=ROOT_DIR / ".env", extra="ignore")

    # --- LLM (open source) ---
    llm_provider: Literal["ollama", "openai_compat"] = "ollama"
    llm_model: str = "qwen2.5:3b"
    ollama_base_url: str = "http://localhost:11434"
    # Proveedor compatible con OpenAI (Groq, HF Inference, OpenRouter...) sirviendo modelos open source
    openai_compat_base_url: str = "https://api.groq.com/openai/v1"
    openai_compat_api_key: SecretStr = SecretStr("")
    llm_temperature: float = Field(0.1, ge=0, le=2)
    llm_max_tokens: int = Field(450, gt=0)
    llm_timeout_s: float = Field(300.0, gt=0)
    llm_max_retries: int = Field(3, ge=0)

    # --- Embeddings / VectorDB ---
    embedding_model: str = "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2"
    chroma_dir: Path = ROOT_DIR / "data" / "chroma"
    docs_dir: Path = ROOT_DIR / "data" / "raw"
    chunk_size: int = Field(900, gt=100)
    chunk_overlap: int = Field(150, ge=0)

    # --- RAG ---
    top_k: int = Field(5, gt=0)
    min_relevance: float = Field(0.25, ge=0, le=1)

    # --- Memoria ---
    memory_strategy: Literal["buffer", "summary", "vector"] = "buffer"
    memory_buffer_turns: int = Field(6, gt=0)
    memory_summary_every: int = Field(4, gt=1)
    memory_vector_k: int = Field(3, gt=0)

    # --- API y Seguridad ---
    cors_origins: str = "*"
    log_level: str = "INFO"
    rate_limit_rpm: int = Field(20, ge=0)
    global_rate_limit_rpm: int = Field(60, ge=0)
    max_body_bytes: int = Field(16_384, gt=0)
    origin_verify_secret: SecretStr = SecretStr("")
    disable_docs: bool = False


@lru_cache
def get_settings() -> Settings:
    return Settings()
