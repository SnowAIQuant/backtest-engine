"""Log in to Kite Connect and store today's access token (run from backend/):

    uv run --extra kite python -m app.data.kite_login

Opens nothing by itself: it prints the Kite login URL. After you log in, Kite redirects to the
redirect URL set on your Kite developer app with ``?request_token=...``; paste that whole URL
(or just the token) here. The token is saved to KITE_TOKEN_FILE (git-ignored ``secrets/``) and
is valid until about 06:00 IST tomorrow.
"""

from __future__ import annotations

import datetime as dt
import sys
from urllib.parse import parse_qs, urlparse

from app.core.config import get_settings
from app.data.sources.kite_auth import KiteAuthError, require_key, save_token, token_path


def request_token_from(text: str) -> str:
    text = text.strip()
    if "request_token=" in text:
        values = parse_qs(urlparse(text).query).get("request_token", [])
        if not values:
            raise ValueError("no request_token in that URL")
        return values[0]
    if not text:
        raise ValueError("nothing pasted")
    return text


def main() -> int:
    s = get_settings()
    try:
        key = require_key(s)
        if s.kite_api_secret is None:
            raise KiteAuthError("KITE_API_SECRET is not set (see .env.example)")
        from kiteconnect import KiteConnect

        kite = KiteConnect(api_key=key)
        print("1. Open this URL and log in:\n\n   " + kite.login_url() + "\n")
        pasted = input("2. Paste the URL you were redirected to (or the request_token): ")
        session = kite.generate_session(
            request_token_from(pasted), api_secret=s.kite_api_secret.get_secret_value()
        )
        path = token_path(s)
        save_token(
            session["access_token"], session.get("user_id", ""), path, dt.datetime.now(dt.UTC)
        )
    except (KiteAuthError, ValueError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    except Exception as exc:  # kiteconnect raises its own exception types
        print(f"error: Kite login failed: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 1
    user = session.get("user_id", "?")
    print(f"Logged in as {user}; token saved to {path} (valid until 06:00 IST).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
