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
    signed_url_ttl_seconds: int = 300
    max_signed_url_ttl_seconds: int = 300

    # Upload limits
    max_upload_bytes: int = 10_000_000
    max_image_pixels: int = 25_000_000
    max_pdf_pages: int = 20
    allowed_upload_extensions: str = "pdf,jpg,jpeg,png,webp"
    upload_rate_limit: str = "20/hour"
    care_plan_rate_limit: str = "30/hour"
    emergency_rate_limit: str = "10/hour"
    emergency_public_rate_limit: str = "60/minute"
    # Redis URI for slowapi when running more than one API worker.
    # Empty means in-process memory storage (one worker only).
    rate_limit_storage_uri: str = ""

    # Privacy (DPDP)
    consent_notice_version: str = "2026-12-22"

    # OCR
    ocr_languages: str = "eng+tam"
    ocr_dpi: int = 200
    ocr_min_text_chars: int = 20
    ocr_confirmation_threshold: float = 0.6

    # LLM fallback chain (free tiers): primary -> groq -> ollama.
    # External providers (Gemini, Groq) are off unless explicitly enabled.
    # Production must keep ALLOW_EXTERNAL_LLM=false unless a signed DPA and
    # consent allow health text to leave the deployment.
    allow_external_llm: bool = False
    llm_provider: str = "gemini"
    gemini_api_key: str = ""
    gemini_model: str = "gemini-2.5-flash"
    groq_api_key: str = ""
    groq_model: str = "llama-3.3-70b-versatile"
    ollama_base_url: str = "http://localhost:11434"
    ollama_model: str = "llama3.1:8b"
    llm_timeout_seconds: float = 30.0
    llm_max_repairs: int = 2

    # Knowledge base / RAG (local e5 embeddings, 384 dimensions)
    kb_embedding_model: str = "intfloat/multilingual-e5-small"
    embedding_dimensions: int = 384
    embedding_device: str = "cpu"
    rag_top_k: int = 5
    rag_similarity_threshold: float = 0.84
    kb_chunk_tokens: int = 500
    kb_chunk_overlap_tokens: int = 50

    # Emergency summary QR links
    emergency_link_ttl_hours: int = 24
    public_base_url: str = "http://localhost:8001"
    web_app_base_url: str = "http://localhost:5173"

    # Phase 8: pilot, support and admin
    support_email: str = "support@arogyabrain.local"
    admin_emails: str = ""
    admin_user_ids: str = ""

    # Phase 8: plans and Razorpay (test mode only)
    razorpay_key_id: str = ""
    razorpay_key_secret: str = ""
    razorpay_webhook_secret: str = ""
    razorpay_test_mode: bool = True
    razorpay_api_base: str = "https://api.razorpay.com/v1"
    razorpay_monthly_plan_id: str = ""
    razorpay_yearly_plan_id: str = ""

    # Phase 8: WhatsApp Business Cloud API (feature flags default off)
    whatsapp_upload_enabled: bool = False
    whatsapp_reminders_enabled: bool = False
    whatsapp_access_token: str = ""
    whatsapp_phone_number_id: str = ""
    whatsapp_app_secret: str = ""
    whatsapp_webhook_verify_token: str = ""
    whatsapp_api_base: str = "https://graph.facebook.com/v20.0"
    whatsapp_otp_ttl_minutes: int = 10

    # Sign-up OTP: Brevo email (free 300/day) and optional Twilio Verify SMS.
    # SMS is off by default. Set SMS_OTP_REQUIRED=true to also send and check
    # the mobile code with Twilio Verify.
    sms_otp_required: bool = False
    signup_otp_ttl_minutes: int = 10
    signup_otp_resend_seconds: int = 60
    signup_otp_max_attempts: int = 5
    otp_provider_timeout_seconds: float = 15.0
    brevo_api_key: str = ""
    brevo_sender_email: str = ""
    brevo_sender_name: str = "Arogya Brain"
    brevo_api_base: str = "https://api.brevo.com/v3"
    twilio_account_sid: str = ""
    twilio_auth_token: str = ""
    twilio_verify_service_sid: str = ""
    twilio_verify_base: str = "https://verify.twilio.com/v2"

    # Phase 8: email reminder delivery
    smtp_host: str = ""
    smtp_port: int = 587
    smtp_user: str = ""
    smtp_pass: str = ""
    smtp_from: str = ""

    # Timezone used to check reminder quiet hours (IANA name).
    reminder_timezone: str = "Asia/Kolkata"

    @property
    def cors_origin_list(self) -> list[str]:
        return [origin.strip() for origin in self.cors_origins.split(",") if origin.strip()]

    @property
    def effective_signed_url_ttl(self) -> int:
        """Signed URLs are capped at 5 minutes (300 seconds)."""
        cap = max(1, min(self.max_signed_url_ttl_seconds, 300))
        return max(1, min(self.signed_url_ttl_seconds, cap))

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
    def supabase_service_configured(self) -> bool:
        return self.supabase_configured and not _is_placeholder(self.supabase_service_role_key)

    @property
    def jwt_configured(self) -> bool:
        return not _is_placeholder(self.supabase_jwt_secret) or self.supabase_configured

    @property
    def gemini_configured(self) -> bool:
        return not _is_placeholder(self.gemini_api_key)

    @property
    def groq_configured(self) -> bool:
        return not _is_placeholder(self.groq_api_key)

    @property
    def ollama_configured(self) -> bool:
        return not _is_placeholder(self.ollama_base_url) and self.ollama_base_url.startswith(
            ("http://", "https://")
        )

    @property
    def admin_email_set(self) -> set[str]:
        return {part.strip().lower() for part in self.admin_emails.split(",") if part.strip()}

    @property
    def admin_user_id_set(self) -> set[str]:
        return {part.strip() for part in self.admin_user_ids.split(",") if part.strip()}

    @property
    def razorpay_payments_configured(self) -> bool:
        return not (
            _is_placeholder(self.razorpay_key_id) or _is_placeholder(self.razorpay_key_secret)
        )

    @property
    def razorpay_webhook_configured(self) -> bool:
        return not _is_placeholder(self.razorpay_webhook_secret)

    @property
    def whatsapp_configured(self) -> bool:
        return not (
            _is_placeholder(self.whatsapp_access_token)
            or _is_placeholder(self.whatsapp_phone_number_id)
        )

    @property
    def smtp_configured(self) -> bool:
        return not (_is_placeholder(self.smtp_host) or _is_placeholder(self.smtp_from))

    @property
    def brevo_configured(self) -> bool:
        return not (_is_placeholder(self.brevo_api_key) or _is_placeholder(self.brevo_sender_email))

    @property
    def twilio_verify_configured(self) -> bool:
        return not (
            _is_placeholder(self.twilio_account_sid)
            or _is_placeholder(self.twilio_auth_token)
            or _is_placeholder(self.twilio_verify_service_sid)
        )

    @property
    def signup_otp_configured(self) -> bool:
        sms_ready = not self.sms_otp_required or self.twilio_verify_configured
        return self.brevo_configured and sms_ready and self.supabase_service_configured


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
