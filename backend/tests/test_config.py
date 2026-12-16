import pytest
from hypothesis import given
from hypothesis import strategies as st

from app.core.config import Settings


@given(st.from_regex(r"[a-z][a-z0-9-]{0,20}", fullmatch=True))
def test_app_name_from_env(name: str) -> None:
    with pytest.MonkeyPatch.context() as mp:
        mp.setenv("APP_NAME", name)
        assert Settings().app_name == name


@pytest.mark.parametrize(
    ("given", "expected"),
    [
        ("postgres://u:p@h:5432/d", "postgresql+psycopg://u:p@h:5432/d"),
        ("postgresql://u:p@h:5432/d", "postgresql+psycopg://u:p@h:5432/d"),
        ("postgresql+psycopg://u:p@h:5432/d", "postgresql+psycopg://u:p@h:5432/d"),
    ],
)
def test_database_url_uses_psycopg(given: str, expected: str) -> None:
    with pytest.MonkeyPatch.context() as mp:
        mp.setenv("DATABASE_URL", given)
        assert Settings().database_url == expected
