"""Strategies owned by the signed-in user. Saving always creates a new immutable version."""

from __future__ import annotations

import datetime as dt
from typing import Any

from fastapi import APIRouter, HTTPException, Response, status
from sqlalchemy import select

from app.api.deps import DB, CurrentUser
from app.api.schemas import (
    Problem,
    SpecIn,
    StrategyDetail,
    StrategyOut,
    ValidationOut,
    VersionDetail,
    VersionOut,
)
from app.api.validation import Report, validate_spec
from app.spec import dump_strategy
from app.store.models import Strategy, StrategyVersion, User

router = APIRouter(prefix="/strategies", tags=["strategies"])


def _location(path: list[str | int]) -> str:
    out = ""
    for part in path:
        out += f"[{part}]" if isinstance(part, int) else (f".{part}" if out else part)
    return out


def problems(items: list[tuple[list[str | int], str]]) -> list[Problem]:
    return [Problem(path=p, location=_location(p), message=m) for p, m in items]


def to_validation(report: Report) -> ValidationOut:
    return ValidationOut(
        valid=report.valid, errors=problems(report.errors), warnings=problems(report.warnings)
    )


def stamped(spec: dict[str, Any], user: User, *, overwrite: bool = True) -> dict[str, Any]:
    """The server records who created a spec: metadata.created_by = 'user-<id>'."""
    metadata = spec.get("metadata")
    if not isinstance(metadata, dict):
        return spec
    if overwrite or "created_by" not in metadata:
        metadata = {**metadata, "created_by": f"user-{user.id}"}
    return {**spec, "metadata": metadata}


def _checked(body: SpecIn, db: DB, user: User) -> tuple[dict[str, Any], Report]:
    report = validate_spec(stamped(body.spec, user), db)
    if not report.valid or report.spec is None:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            {"message": "the spec is not valid", **to_validation(report).model_dump()},
        )
    return dump_strategy(report.spec), report


def owned(db: DB, user: User, strategy_id: int) -> Strategy:
    strategy = db.get(Strategy, strategy_id)
    if strategy is None or strategy.owner_id != user.id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "strategy not found")
    return strategy


def version_row(db: DB, strategy: Strategy, version: int | None = None) -> StrategyVersion:
    row = db.scalars(
        select(StrategyVersion).where(
            StrategyVersion.strategy_id == strategy.id,
            StrategyVersion.version == (version or strategy.latest_version),
        )
    ).one_or_none()
    if row is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, f"version {version} not found")
    return row


def _detail(
    strategy: Strategy, spec: dict[str, Any], report: Report | None = None
) -> StrategyDetail:
    return StrategyDetail(
        **StrategyOut.model_validate(strategy).model_dump(),
        spec=spec,
        warnings=problems(report.warnings) if report else [],
    )


def _without_version(spec: dict[str, Any]) -> dict[str, Any]:
    return {**spec, "metadata": {k: v for k, v in spec["metadata"].items() if k != "version"}}


@router.post("/validate")
def validate(body: SpecIn, db: DB, user: CurrentUser) -> ValidationOut:
    """Check a spec without saving it: schema, compiler rules, charges profile and that the
    instruments have market data. Errors and warnings carry a JSON path into the spec.
    ``metadata.created_by`` may be left out; the server fills it in on save."""
    return to_validation(validate_spec(stamped(body.spec, user, overwrite=False), db))


@router.get("")
def list_strategies(db: DB, user: CurrentUser) -> list[StrategyOut]:
    rows = db.scalars(
        select(Strategy).where(Strategy.owner_id == user.id).order_by(Strategy.updated_at.desc())
    )
    return [StrategyOut.model_validate(s) for s in rows]


@router.post("", status_code=status.HTTP_201_CREATED)
def create_strategy(body: SpecIn, db: DB, user: CurrentUser) -> StrategyDetail:
    spec, report = _checked(body, db, user)
    spec["metadata"]["version"] = 1
    meta = spec["metadata"]
    strategy = Strategy(
        owner_id=user.id,
        name=meta["name"],
        description=meta.get("description", ""),
        latest_version=1,
    )
    strategy.versions.append(StrategyVersion(version=1, spec=spec))
    db.add(strategy)
    db.commit()
    db.refresh(strategy)
    return _detail(strategy, spec, report)


@router.get("/{strategy_id}")
def get_strategy(strategy_id: int, db: DB, user: CurrentUser) -> StrategyDetail:
    strategy = owned(db, user, strategy_id)
    return _detail(strategy, version_row(db, strategy).spec)


@router.put("/{strategy_id}")
def save_strategy(strategy_id: int, body: SpecIn, db: DB, user: CurrentUser) -> StrategyDetail:
    """Save a new version. An unchanged spec (ignoring metadata.version) adds no version."""
    strategy = owned(db, user, strategy_id)
    spec, report = _checked(body, db, user)
    latest = version_row(db, strategy).spec
    if _without_version(spec) == _without_version(latest):
        return _detail(strategy, latest, report)
    number = strategy.latest_version + 1
    spec["metadata"]["version"] = number
    db.add(StrategyVersion(strategy_id=strategy.id, version=number, spec=spec))
    strategy.latest_version = number
    strategy.name = spec["metadata"]["name"]
    strategy.description = spec["metadata"].get("description", "")
    strategy.updated_at = dt.datetime.now(dt.UTC)
    db.commit()
    db.refresh(strategy)
    return _detail(strategy, spec, report)


@router.delete("/{strategy_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_strategy(strategy_id: int, db: DB, user: CurrentUser) -> Response:
    """Delete the strategy with all its versions and backtests."""
    db.delete(owned(db, user, strategy_id))
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/{strategy_id}/versions")
def list_versions(strategy_id: int, db: DB, user: CurrentUser) -> list[VersionOut]:
    strategy = owned(db, user, strategy_id)
    rows = db.scalars(
        select(StrategyVersion)
        .where(StrategyVersion.strategy_id == strategy.id)
        .order_by(StrategyVersion.version.desc())
    )
    return [VersionOut.model_validate(v) for v in rows]


@router.get("/{strategy_id}/versions/{version}")
def get_version(strategy_id: int, version: int, db: DB, user: CurrentUser) -> VersionDetail:
    row = version_row(db, owned(db, user, strategy_id), version)
    return VersionDetail(version=row.version, created_at=row.created_at, spec=row.spec)
