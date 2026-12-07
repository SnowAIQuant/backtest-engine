from app.api.openapi import OPENAPI_PATH, render


def test_openapi_file_is_current() -> None:
    assert OPENAPI_PATH.read_text("utf-8") == render(), (
        "docs/openapi.json is stale; run `make openapi` in backend/ and `npm run gen:api` "
        "in frontend/"
    )
