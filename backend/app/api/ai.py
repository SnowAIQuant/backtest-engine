"""Natural-language strategy creation. Returns a spec for the user to review; never saves or
runs anything."""

from __future__ import annotations

import datetime as dt
import logging
import time
from functools import cache
from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, Response, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.ai.client import anthropic_create
from app.ai.service import AiError, CreateMessage, Outcome, Trace, strategy_from_text
from app.api.deps import DB, CurrentUser, fresh_catalog
from app.api.schemas import AiStrategyIn, AiStrategyOut
from app.api.strategies import problems, stamped
from app.api.validation import validate_spec
from app.core.config import Settings, get_settings
from app.data.models import Instrument, Ohlcv
from app.store.models import AiRequest, User

log = logging.getLogger(__name__)

router = APIRouter(prefix="/ai", tags=["ai"])

MAX_INSTRUMENTS = 200


@cache
def get_ai_create() -> CreateMessage:
    """How requests reach the model (overridden in tests). One client per process."""
    s = get_settings()
    if s.ai_provider == "local":
        from app.ai.local import local_create

        return local_create(s)
    return anthropic_create(s)


AiCreate = Annotated[CreateMessage, Depends(get_ai_create)]


def _check_rate(db: Session, user: User, settings: Settings, response: Response) -> None:
    now = dt.datetime.now(dt.UTC)
    for window, limit, label in (
        (dt.timedelta(hours=1), settings.ai_requests_per_hour, "hour"),
        (dt.timedelta(days=1), settings.ai_requests_per_day, "day"),
    ):
        since = now - window
        count, oldest = db.execute(
            select(func.count(), func.min(AiRequest.created_at)).where(
                AiRequest.user_id == user.id, AiRequest.created_at > since
            )
        ).one()
        if count >= limit:
            retry = max(1, int((oldest + window - now).total_seconds()) + 1)
            raise HTTPException(
                status.HTTP_429_TOO_MANY_REQUESTS,
                f"you've used all {limit} AI requests for this {label}; "
                f"try again in {retry // 60 + 1} min",
                headers={"Retry-After": str(retry)},
            )
        response.headers[f"X-AI-Remaining-{label.capitalize()}"] = str(limit - count - 1)


def _instruments(db: Session) -> list[str]:
    """'NSE:TCS (Tata Consultancy Services): 1d 2015-01-01..2024-12-31' for each with data."""
    rows = db.execute(
        select(
            Instrument.exchange,
            Instrument.symbol,
            Instrument.name,
            Ohlcv.timeframe,
            func.min(Ohlcv.ts),
            func.max(Ohlcv.ts),
        )
        .join(Ohlcv, Ohlcv.instrument_id == Instrument.id)
        .group_by(Instrument.id, Ohlcv.timeframe)
        .order_by(Instrument.symbol, Ohlcv.timeframe)
    ).all()
    out: dict[str, list[str]] = {}
    names: dict[str, str] = {}
    for exchange, symbol, name, timeframe, first, last in rows:
        key = f"{exchange}:{symbol}"
        names[key] = name or ""
        out.setdefault(key, []).append(f"{timeframe} {first.date()}..{last.date()}")
    return [
        f"{key}{f' ({names[key]})' if names[key] else ''}: {', '.join(cov)}"
        for key, cov in list(out.items())[:MAX_INSTRUMENTS]
    ]


def _finish(db: Session, row: AiRequest, trace: Trace, started: float, **fields: Any) -> None:
    row.attempts = trace.attempts
    row.turns = trace.turns
    row.input_tokens = trace.input_tokens
    row.output_tokens = trace.output_tokens
    row.duration_ms = int((time.monotonic() - started) * 1000)
    for k, v in fields.items():
        setattr(row, k, v)
    db.commit()


@router.post("/strategy-from-text", dependencies=[Depends(fresh_catalog)])
def strategy_from_text_endpoint(
    body: AiStrategyIn, db: DB, user: CurrentUser, create: AiCreate, response: Response
) -> AiStrategyOut:
    """Turn a description (or a change to ``current_spec``) into a validated spec.

    The result is a proposal: the client shows it for review and the user accepts it before it
    replaces anything. Errors: 429 over the per-user limits, 422 when the model can't produce a
    valid spec (with the last problems) or declines, 502/503 when the AI service fails or isn't
    configured.
    """
    settings = get_settings()
    _check_rate(db, user, settings, response)
    row = AiRequest(
        user_id=user.id,
        model=settings.ai_model,
        prompt=body.text,
        modifies_spec=body.current_spec is not None,
    )
    db.add(row)
    db.commit()  # counts towards the limit even if the request fails
    trace = Trace()
    started = time.monotonic()
    try:
        outcome: Outcome = strategy_from_text(
            body.text,
            body.current_spec,
            create=create,
            validate=lambda spec: validate_spec(stamped(spec, user, overwrite=False), db),
            settings=settings,
            instruments=_instruments(db),
            today=dt.date.today().isoformat(),
            trace=trace,
        )
    except AiError as e:
        log.warning("ai request %d failed (%s): %s", row.id, e.outcome, e.message)
        _finish(db, row, trace, started, status=e.outcome, error=e.message)
        raise HTTPException(
            e.status,
            {"message": e.message, "errors": [p.model_dump() for p in problems(e.problems)]},
        ) from e
    except Exception as e:
        log.exception("ai request %d crashed", row.id)
        _finish(db, row, trace, started, status="error", error=repr(e))
        raise
    out = AiStrategyOut(
        status=outcome.status,
        spec=outcome.spec,
        explanation=outcome.explanation,
        assumptions=problems(outcome.assumptions),
        unsupported=outcome.unsupported,
        warnings=problems(outcome.warnings),
        model=settings.ai_model,
        attempts=trace.attempts,
        request_id=row.id,
    )
    _finish(db, row, trace, started, status=outcome.status, result=out.model_dump(mode="json"))
    log.info(
        "ai request %d: %s after %d attempt(s), %d in / %d out tokens",
        row.id,
        outcome.status,
        trace.attempts,
        trace.input_tokens,
        trace.output_tokens,
    )
    return out
