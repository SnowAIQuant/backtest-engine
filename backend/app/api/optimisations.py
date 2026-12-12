"""Parameter optimisation, walk-forward analysis and the out-of-sample holdout."""

from __future__ import annotations

import datetime as dt
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from sqlalchemy import func, select

from app.api.backtests import check_limits
from app.api.deps import DB, CurrentUser, HoldoutEnqueueDep, OptimiseEnqueueDep, require_kite
from app.api.schemas import HoldoutOut, OptimisationIn, OptimisationOut, TrialOut
from app.api.strategies import owned, version_row
from app.core.config import get_settings
from app.optimise.plan import PlanError, make_plan
from app.spec import parse_strategy
from app.store.models import Optimisation, OptimisationTrial, StrategyVersion, User
from app.workers.optimise_jobs import (
    active_optimisations,
    expire_stale_optimisations,
    progress,
)

router = APIRouter(prefix="/optimisations", tags=["optimisations"])

MAX_SKIPPED_SHOWN = 10


def _earlier_reveals(db: DB, opt: Optimisation) -> int:
    strategy_id = opt.version.strategy_id
    return int(
        db.scalar(
            select(func.count())
            .select_from(Optimisation)
            .join(StrategyVersion, Optimisation.strategy_version_id == StrategyVersion.id)
            .where(
                StrategyVersion.strategy_id == strategy_id,
                Optimisation.id != opt.id,
                Optimisation.holdout_revealed_at.is_not(None),
                Optimisation.holdout_revealed_at
                < (opt.holdout_revealed_at or dt.datetime.max.replace(tzinfo=dt.UTC)),
            )
        )
        or 0
    )


def optimisation_out(db: DB, opt: Optimisation) -> OptimisationOut:
    done, total = progress(db, opt)
    params = opt.params
    holdout = params["periods"]["holdout"]
    stage_share = 0.95 if opt.status in ("queued", "running") else 1.0
    return OptimisationOut(
        id=opt.id,
        strategy_id=opt.version.strategy_id,
        strategy_name=opt.version.spec["metadata"]["name"],
        version=opt.version.version,
        kind=opt.kind,
        status=opt.status,
        stage=opt.stage,
        progress=round(stage_share * done / total, 3) if total else 0.0,
        trials_done=done,
        trials_total=total,
        error=opt.error,
        created_at=opt.created_at,
        finished_at=opt.finished_at,
        request={
            k: params[k]
            for k in ("ranges", "objective", "fill_mode", "holdout_percent", "walk_forward")
        },
        periods=params["periods"],
        skipped=params.get("skipped", []),
        result=opt.result,
        min_trades=get_settings().min_trades_to_trust,
        holdout=HoldoutOut(
            status=opt.holdout_status,
            start=dt.date.fromisoformat(holdout["start"]) if holdout else None,
            end=dt.date.fromisoformat(holdout["end"]) if holdout else None,
            result=opt.holdout_result if opt.holdout_status in ("revealed", "failed") else None,
            revealed_at=opt.holdout_revealed_at,
            earlier_reveals=_earlier_reveals(db, opt) if holdout else 0,
        ),
    )


def owned_optimisation(db: DB, user: User, optimisation_id: int) -> Optimisation:
    opt = db.get(Optimisation, optimisation_id)
    if opt is None or opt.owner_id != user.id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "optimisation not found")
    return opt


@router.post("", status_code=status.HTTP_202_ACCEPTED, dependencies=[Depends(require_kite)])
def create_optimisation(
    body: OptimisationIn, db: DB, user: CurrentUser, enqueue: OptimiseEnqueueDep
) -> OptimisationOut:
    """Plan the trials (every combination x every in-sample period) and queue them; they run in
    parallel, then the results are combined. The holdout, if any, is not touched."""
    s = get_settings()
    strategy = owned(db, user, body.strategy_id)
    version = version_row(db, strategy, body.version)
    check_limits(parse_strategy(version.spec))
    try:
        plan = make_plan(version.spec, body, s.max_optimisation_trials)
    except PlanError as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(exc)) from exc
    expire_stale_optimisations(db, user.id)
    if active_optimisations(db, user.id) >= s.max_concurrent_optimisations_per_user:
        raise HTTPException(
            status.HTTP_429_TOO_MANY_REQUESTS,
            "an optimisation is already running; wait for it to finish",
        )
    request: dict[str, Any] = body.model_dump(mode="json", exclude={"strategy_id", "version"})
    opt = Optimisation(
        owner_id=user.id,
        strategy_version_id=version.id,
        kind="walk_forward" if body.walk_forward else "grid",
        params={
            **request,
            "periods": plan.periods(),
            "skipped": plan.skipped[:MAX_SKIPPED_SHOWN],
            "skipped_count": len(plan.skipped),
        },
    )
    db.add(opt)
    db.flush()
    trials = [
        OptimisationTrial(
            optimisation_id=opt.id,
            window=window,
            values=list(values),
            start_date=period.start,
            end_date=period.end,
        )
        for window, values, period in plan.trials
    ]
    db.add_all(trials)
    db.commit()
    try:
        enqueue(opt.id, [t.id for t in trials])
    except Exception as exc:  # broker down
        opt.status, opt.stage = "failed", "failed"
        opt.error = f"could not queue the job: {type(exc).__name__}"
        opt.finished_at = dt.datetime.now(dt.UTC)
        db.commit()
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, opt.error) from exc
    db.refresh(opt)
    return optimisation_out(db, opt)


@router.get("")
def list_optimisations(
    db: DB,
    user: CurrentUser,
    strategy_id: int | None = None,
    limit: int = Query(50, ge=1, le=200),
) -> list[OptimisationOut]:
    expire_stale_optimisations(db, user.id)
    stmt = (
        select(Optimisation)
        .where(Optimisation.owner_id == user.id)
        .order_by(Optimisation.id.desc())
        .limit(limit)
    )
    if strategy_id is not None:
        stmt = stmt.join(StrategyVersion).where(StrategyVersion.strategy_id == strategy_id)
    return [optimisation_out(db, o) for o in db.scalars(stmt)]


@router.get("/{optimisation_id}")
def get_optimisation(optimisation_id: int, db: DB, user: CurrentUser) -> OptimisationOut:
    expire_stale_optimisations(db, user.id)
    return optimisation_out(db, owned_optimisation(db, user, optimisation_id))


@router.get("/{optimisation_id}/trials")
def list_trials(
    optimisation_id: int, db: DB, user: CurrentUser, window: int | None = None
) -> list[TrialOut]:
    opt = owned_optimisation(db, user, optimisation_id)
    return [
        TrialOut(
            id=t.id,
            window=t.window,
            values=t.values,
            start_date=t.start_date,
            end_date=t.end_date,
            status=t.status,
            metrics=t.metrics,
            error=t.error,
        )
        for t in opt.trials
        if window is None or t.window == window
    ]


@router.post(
    "/{optimisation_id}/holdout",
    status_code=status.HTTP_202_ACCEPTED,
    dependencies=[Depends(require_kite)],
)
def reveal_holdout(
    optimisation_id: int, db: DB, user: CurrentUser, enqueue: HoldoutEnqueueDep
) -> OptimisationOut:
    """Backtest the recommended parameters on the reserved holdout. Once seen, the holdout is
    no longer unseen data: re-optimising after looking at it fits to it."""
    opt = owned_optimisation(db, user, optimisation_id)
    if opt.status != "succeeded":
        raise HTTPException(status.HTTP_409_CONFLICT, "the optimisation hasn't finished")
    if opt.holdout_status == "none":
        raise HTTPException(status.HTTP_409_CONFLICT, "this optimisation has no holdout")
    if opt.holdout_status in ("running", "revealed"):
        return optimisation_out(db, opt)
    opt.holdout_status = "running"
    db.commit()
    try:
        enqueue(opt.id)
    except Exception as exc:
        opt.holdout_status = "failed"
        opt.holdout_result = {"error": f"could not queue the job: {type(exc).__name__}"}
        db.commit()
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "could not queue the job") from exc
    db.refresh(opt)
    return optimisation_out(db, opt)


@router.delete("/{optimisation_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_optimisation(optimisation_id: int, db: DB, user: CurrentUser) -> Response:
    db.delete(owned_optimisation(db, user, optimisation_id))
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)
