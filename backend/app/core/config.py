"""Application settings loaded from environment variables / .env."""

from functools import lru_cache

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


@lru_cache
def get_settings() -> Settings:
    return Settings()
