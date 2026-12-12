"""FastAPI application entrypoint."""

import logging

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.api.ai import router as ai_router
from app.api.auth import router as auth_router
from app.api.backtests import router as backtests_router
from app.api.health import router as health_router
from app.api.kite import router as kite_router
from app.api.market import router as market_router
from app.api.optimisations import router as optimisations_router
from app.api.reference import router as reference_router
from app.api.strategies import router as strategies_router
from app.core.config import get_settings
from app.data.market import MarketDataError

DEFAULT_SECRET = "dev-insecure-secret-change-me"


def create_app() -> FastAPI:
    settings = get_settings()
    if settings.environment != "development" and settings.jwt_secret == DEFAULT_SECRET:
        raise RuntimeError("set JWT_SECRET outside development")
    if settings.jwt_secret == DEFAULT_SECRET:
        logging.getLogger(__name__).warning("using the development JWT secret")
    app = FastAPI(title="Backtesting Engine API", version="0.1.0")
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_methods=["*"],
        allow_headers=["*"],
    )
    for router in (
        health_router,
        auth_router,
        strategies_router,
        backtests_router,
        reference_router,
        ai_router,
        optimisations_router,
        kite_router,
        market_router,
    ):
        app.include_router(router)

    @app.exception_handler(MarketDataError)
    def market_data_error(_: Request, exc: MarketDataError) -> JSONResponse:
        return JSONResponse({"detail": str(exc)}, status_code=exc.status)

    return app


app = create_app()
