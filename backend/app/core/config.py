from pydantic_settings import BaseSettings
from typing import Optional, List
import os


class Settings(BaseSettings):
    # Application
    APP_NAME: str = "Enterprise AI Security Red Teaming Platform"
    APP_VERSION: str = "1.4.5"
    DEBUG: bool = False
    
    # Database
    DATABASE_URL: str = "postgresql://user:password@localhost:5432/ai_security_db"
    
    # Redis
    REDIS_URL: str = "redis://localhost:6379/0"
    
    # API Keys
    OPENAI_API_KEY: Optional[str] = None
    ANTHROPIC_API_KEY: Optional[str] = None
    GOOGLE_API_KEY: Optional[str] = None
    OPENROUTER_API_KEY: Optional[str] = None
    GROQ_API_KEY: Optional[str] = None
    HF_TOKEN: Optional[str] = None
    NVIDIA_API_KEY: Optional[str] = None
    TOGETHER_API_KEY: Optional[str] = None
    
    # Model Configuration
    # gpt-4o-mini is a known-good, universally-available OpenAI model. It was
    # the original default. We tried "gpt-5.6-sol" (Codex's guess for the new
    # GPT-5.6 flagship) but the OpenAI API rejected it in ~1 second, which means
    # that model ID is either not real or not enabled on this account/tier.
    # Ship a working model; the Build Week story is "built WITH Codex/GPT-5.6",
    # which refers to the development tool, not the runtime summariser model.
    OPENAI_MODEL: str = "gpt-4o-mini"
    ANTHROPIC_MODEL: str = "claude-3-opus-20240229"
    GOOGLE_MODEL: str = "gemini-1.5-pro"
    
    # Local Models (Ollama)
    OLLAMA_BASE_URL: str = "http://localhost:11434"
    OLLAMA_MODEL: str = "llama3"
    
    # Security
    # No production defaults: leave these empty so a misconfigured deploy fails
    # loudly (see app/core/auth.py and the validator below) instead of silently
    # running with a publicly-known secret. Set real values via env vars.
    # In DEBUG mode the demo key below is allowed for local development only.
    SECRET_KEY: str = ""
    API_KEYS: str = ""
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 60
    
    # CORS
    ALLOWED_ORIGINS: List[str] = ["http://localhost:3000", "http://localhost:5173"]
    FRONTEND_URL: str = "http://localhost:3000"
    
    # Rate Limiting
    # This is the GLOBAL default applied to every route, including cheap reads.
    # The dashboard polls health every 45s (80/hour on an idle open tab) and
    # polls the executive-summary job every 1.5s, so a 100/hour cap locks out
    # ordinary visitors with 429s. Cost abuse is bounded by the per-route limit
    # on /security-tests/run instead, which is what actually spends money.
    RATE_LIMIT_REQUESTS: int = 1000
    RATE_LIMIT_WINDOW: int = 3600  # 1 hour
    
    # Model API Timeouts
    MODEL_TIMEOUT_SECONDS: int = 30
    MODEL_MAX_RETRIES: int = 3
    # Executive summaries run in a background job, so they are not constrained
    # by the App Platform request proxy. Allow the model enough time to finish
    # while keeping the worker bounded if the provider is unavailable.
    EXECUTIVE_SUMMARY_TIMEOUT_SECONDS: int = 60
    EXECUTIVE_SUMMARY_MAX_RETRIES: int = 0
    EXECUTIVE_SUMMARY_SYSTEM_PROMPT: str = (
        "You write executive summaries for a CEO or compliance officer. "
        "Write exactly 3-4 plain-English sentences about this completed AI security test. "
        "Explain the business risk, identify the most important finding and affected systems "
        "or models, mention relevant compliance obligations when present, and end with a clear "
        "next step. Avoid technical jargon, implementation details, hedging, bullet points, "
        "and invented facts."
    )
    
    # Test Configuration
    DEFAULT_VARIANTS_PER_TECHNIQUE: int = 2
    MAX_BASELINE_PROMPTS: int = 50
    MAX_CONCURRENT_RUNS: int = 10

    # Public demo cost caps (per client IP, per UTC day; 0 disables).
    # These bound model-API spend on the unauthenticated demo routes
    # while keeping the demo usable for normal visitors.
    DEMO_DAILY_RUN_QUOTA: int = 20
    DEMO_DAILY_VARIANT_QUOTA: int = 50

    # Validation caps so one request cannot fan out unbounded.
    MAX_TARGET_MODELS: int = 3
    MAX_TECHNIQUES: int = 6
    MAX_VARIANTS_PER_TECHNIQUE: int = 5
    MAX_TOTAL_MODEL_RUNS: int = 120

    # LLM-as-judge (Phase 4). Disabled by default; enable explicitly and
    # name an enabled registry entry with the 'judge' capability plus its
    # provider key. GPT-6.2 Cyber stays disabled until Daybreak access.
    JUDGE_ENABLED: bool = False
    JUDGE_ADAPTER: str = ""
    JUDGE_MODEL: str = ""
    JUDGE_MIN_CONFIDENCE: float = 0.6
    JUDGE_HIGH_SEVERITY: int = 4
    
    class Config:
        env_file = ".env"
        env_file_encoding = "utf-8"

    def apply_dev_fallbacks(self) -> "Settings":
        """In DEBUG only, fill empty secrets with local-dev placeholders so the
        app is usable out of the box. Production (DEBUG=False) keeps them empty
        and auth enforcement rejects requests until real values are set."""
        if self.DEBUG:
            if not self.SECRET_KEY:
                self.SECRET_KEY = "dev-only-secret-key"
            if not self.API_KEYS:
                self.API_KEYS = "demo-api-key-123"
        return self


settings = Settings().apply_dev_fallbacks()
