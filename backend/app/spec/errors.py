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


def format_errors(exc: ValidationError) -> list[str]:
    """One line per error: ``dotted.path: message``."""
    lines: list[str] = []
    for err in exc.errors(include_url=False):
        parts = [str(p) for p in err["loc"] if not (isinstance(p, str) and _is_tag(p))]
        path = ".".join(parts) or "(spec)"
        msg = err["msg"].removeprefix("Value error, ")
        ctx = err.get("ctx") or {}
        if err["type"] == "union_tag_invalid":
            disc = str(ctx["discriminator"]).strip("'")
            msg = f"unknown {disc} {ctx['tag']!r}; expected one of: {ctx['expected_tags']}"
        lines.append(f"{path}: {msg}")
    return lines


def _is_tag(part: str) -> bool:
    return part in _UNION_TAGS or part.isupper() or part.startswith("function-")
