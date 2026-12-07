"""Turn Pydantic validation errors into short, readable messages for the UI and the LLM."""

from pydantic import ValidationError

# Discriminator tags that Pydantic inserts into error locations; they are not JSON keys.
_UNION_TAGS = {
    "price",
    "constant",
    "indicator",
    "compare",
    "all",
    "any",
    "not",
    "pct",
    "points",
    "atr",
    "risk_reward",
    "bars",
    "fixed_quantity",
    "fixed_capital",
    "percent_equity",
    "risk_percent",
    "ticks",
    "equity",
}


def error_items(exc: ValidationError) -> list[tuple[list[str | int], str]]:
    """(JSON path, message) per error. The path has keys and list indices as they appear in
    the spec document (union tags removed); an empty path means the spec as a whole."""
    items: list[tuple[list[str | int], str]] = []
    for err in exc.errors(include_url=False):
        path: list[str | int] = [p for p in err["loc"] if not (isinstance(p, str) and _is_tag(p))]
        msg = err["msg"].removeprefix("Value error, ")
        ctx = err.get("ctx") or {}
        if err["type"] == "union_tag_invalid":
            disc = str(ctx["discriminator"]).strip("'")
            msg = f"unknown {disc} {ctx['tag']!r}; expected one of: {ctx['expected_tags']}"
        items.append((path, msg))
    return items


def format_errors(exc: ValidationError) -> list[str]:
    """One line per error: ``dotted.path: message``."""
    return [
        f"{'.'.join(str(p) for p in path) or '(spec)'}: {msg}" for path, msg in error_items(exc)
    ]


def _is_tag(part: str) -> bool:
    return part in _UNION_TAGS or part.isupper() or part.startswith("function-")
