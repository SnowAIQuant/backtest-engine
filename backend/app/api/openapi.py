"""Write the OpenAPI schema to docs/openapi.json (the frontend client is generated from it).

Run: ``make openapi`` from backend/, then ``npm run gen:api`` in frontend/.
"""

import json
from pathlib import Path
from typing import Any

OPENAPI_PATH = Path(__file__).resolve().parents[3] / "docs" / "openapi.json"


def build_openapi() -> dict[str, Any]:
    from app.main import app

    return app.openapi()


def render() -> str:
    return json.dumps(build_openapi(), indent=2, sort_keys=True) + "\n"


def main() -> None:
    OPENAPI_PATH.write_text(render(), encoding="utf-8")
    print(f"wrote {OPENAPI_PATH}")


if __name__ == "__main__":
    main()
