"""Application settings loaded from environment variables.

Every secret has an empty default. Empty or placeholder values mean
"not configured" and never fall back to a hardcoded credential.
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

    app_name: str = "Arogya Brain API"
    app_env: str = "development"
    log_level: str = "INFO"
    api_prefix: str = "/api/v1"
    cors_origins: str = "http://localhost:5173"

    # Supabase (free tier)
    supabase_url: str = ""
    supabase_anon_key: str = ""
    supabase_service_role_key: str = ""
    supabase_jwt_secret: str = ""
    supabase_jwt_audience: str = "authenticated"
    supabase_timeout_seconds: float = 20.0

    # Storage
    documents_bucket: str = "documents"
    signed_url_ttl_seconds: int = 3600

    # Upload limits
    max_upload_bytes: int = 10_000_000
    allowed_upload_extensions: str = "pdf,jpg,jpeg,png,webp"
    upload_rate_limit: str = "20/hour"

    # OCR
    ocr_languages: str = "eng+tam"
    ocr_dpi: int = 200
    ocr_min_text_chars: int = 20
    ocr_confirmation_threshold: float = 0.6

    @property
    def cors_origin_list(self) -> list[str]:
        return [origin.strip() for origin in self.cors_origins.split(",") if origin.strip()]

    @property
    def allowed_extensions(self) -> set[str]:
        return {
            part.strip().lower().lstrip(".")
            for part in self.allowed_upload_extensions.split(",")
            if part.strip()
        }

    @property
    def supabase_configured(self) -> bool:
        return not (
            _is_placeholder(self.supabase_url) or _is_placeholder(self.supabase_anon_key)
        ) and self.supabase_url.startswith(("http://", "https://"))

    @property
    def jwt_configured(self) -> bool:
        return not _is_placeholder(self.supabase_jwt_secret) or self.supabase_configured


def _is_placeholder(value: str) -> bool:
    text = (value or "").strip().lower()
    if not text:
        return True
    if text.startswith("your-") or "your-project-ref" in text:
        return True
    return text in {"changeme", "none", "null", "replace-me"}


@lru_cache
def get_settings() -> Settings:
    return Settings()
