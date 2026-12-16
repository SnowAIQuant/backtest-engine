"""Application settings loaded from environment variables / .env."""

from functools import lru_cache
from typing import Literal

from pydantic import SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    # Repo-root .env first, then backend/.env; real environment variables override both.
    model_config = SettingsConfigDict(
        env_file=("../.env", ".env"), env_file_encoding="utf-8", extra="ignore"
    )

    app_name: str = "backtest-api"
    environment: str = "development"
    database_url: str = "postgresql+psycopg://backtest:backtest@localhost:5432/backtest"
    redis_url: str = "redis://localhost:6379/0"
    cors_origins: list[str] = ["http://localhost:3000"]

    # Metrics. Annual risk-free rate as a fraction; 6.5% approximates the yield on Indian
    # 91-day T-bills in 2024-25. Review periodically (RBI / T-bill auction results).
    risk_free_rate: float = 0.065
    trading_days_per_year: int = 252

    # Auth. Set JWT_SECRET in every non-development environment.
    jwt_secret: str = "dev-insecure-secret-change-me"
    jwt_algorithm: str = "HS256"
    jwt_expire_minutes: int = 60 * 24

    # Backtest job limits.
    max_range_days_daily: int = 366 * 20  # 1d strategies: at most ~20 years per run
    max_range_days_intraday: int = 366 * 2  # intraday strategies: at most ~2 years per run
    max_bars_per_run: int = 1_000_000  # bars across all instruments, warm-up included
    max_concurrent_jobs_per_user: int = 2
    job_timeout_seconds: int = 300

    # Optimisation (app/optimise): trials across all windows, and when results are trusted.
    max_optimisation_trials: int = 400
    max_concurrent_optimisations_per_user: int = 1
    min_trades_to_trust: int = 30  # fewer trades than this gets a "too few trades" warning

    # Natural-language strategies (app/ai). With no key the SDK's own credential lookup is
    # used (e.g. an `ant auth login` profile); without any, /ai returns 503.
    # Zerodha Kite Connect: the source of all market data. Users enter their own keys in the app.
    kite_requests_per_second: float = 3.0

    # Which model answers /ai: "anthropic" (Claude API) or "local" (any OpenAI-compatible
    # server: Ollama, llama.cpp, vLLM, LM Studio). See docs/ai.md.
    ai_provider: Literal["anthropic", "local"] = "anthropic"
    local_ai_base_url: str = "http://localhost:11434/v1"
    local_ai_model: str = "qwen3:14b"
    local_ai_api_key: SecretStr | None = None
    local_ai_timeout_seconds: int = 600

    @field_validator("database_url")
    @classmethod
    def _psycopg_driver(cls, url: str) -> str:
        """Hosts such as Render give plain postgres:// URLs; the app uses the psycopg 3 driver."""
        for prefix in ("postgresql://", "postgres://"):
            if url.startswith(prefix):
                return "postgresql+psycopg://" + url.removeprefix(prefix)
        return url

    anthropic_api_key: SecretStr | None = None
    anthropic_model: str = "claude-opus-5-5"
    ai_effort: str = "medium"  # low | medium | high | xhigh | max; "" leaves it to the model
    ai_refusal_fallback: bool = True  # server-side fallback model on a refusal (beta)
    ai_max_tokens: int = 16000
    ai_timeout_seconds: float = 180.0
    ai_max_repairs: int = 2  # extra turns to fix a spec that fails validation
    ai_requests_per_hour: int = 20  # per user
    ai_requests_per_day: int = 100  # per user

    @property
    def ai_model(self) -> str:
        """The model that answers /ai, for logs and responses."""
        return self.local_ai_model if self.ai_provider == "local" else self.anthropic_model


@lru_cache
def get_settings() -> Settings:
    return Settings()
