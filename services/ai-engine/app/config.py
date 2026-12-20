"""Application settings loaded from environment variables.

No secret has a real default. Empty values mean "provider not configured".
"""

from __future__ import annotations

from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    app_name: str = "Arogya Brain AI Engine"
    app_env: str = "development"
    log_level: str = "INFO"
    cors_origins: str = "http://localhost:5173"

    # Supabase (free tier)
    supabase_url: str = ""
    supabase_service_role_key: str = ""
    supabase_timeout_seconds: float = 20.0

    # LLM fallback chain: Gemini -> Groq -> Ollama
    gemini_api_key: str = ""
    gemini_model: str = "gemini-2.5-flash"
    groq_api_key: str = ""
    groq_model: str = "llama-3.3-70b-versatile"
    ollama_base_url: str = "http://localhost:11434"
    ollama_model: str = "llama3.1:8b"
    llm_timeout_seconds: float = 45.0

    # Local embeddings
    embedding_model: str = "all-MiniLM-L6-v2"
    embedding_dimensions: int = 384
    embedding_device: str = "cpu"

    # OCR (Tesseract language packs, joined with +)
    ocr_languages: str = "eng+tam"

    # Ingestion limits
    max_upload_bytes: int = 10_000_000
    max_text_chars: int = 100_000

    # Memory chunking
    memory_chunk_chars: int = 900
    memory_chunk_overlap: int = 120
    max_memory_chunks_per_document: int = 20

    @property
    def cors_origin_list(self) -> list[str]:
        return [origin.strip() for origin in self.cors_origins.split(",") if origin.strip()]

    @property
    def configured_llm_providers(self) -> list[str]:
        providers: list[str] = []
        if self.gemini_api_key:
            providers.append("gemini")
        if self.groq_api_key:
            providers.append("groq")
        if self.ollama_base_url:
            providers.append("ollama")
        return providers


@lru_cache
def get_settings() -> Settings:
    return Settings()
