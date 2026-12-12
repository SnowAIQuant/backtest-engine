"""Set a new password for this copy's account (there is no reset email). From the repo folder:

docker compose exec api python -m app.reset_password
"""

from __future__ import annotations

import argparse
import getpass
import sys
from collections.abc import Callable

from sqlalchemy import select

from app.core.db import session_factory
from app.core.security import hash_password
from app.store.models import User


def main(argv: list[str] | None = None, ask: Callable[[str], str] = getpass.getpass) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--email", help="not needed if there is only one account")
    args = parser.parse_args(argv)
    with session_factory()() as session:
        users = session.scalars(select(User)).all()
        if args.email:
            users = [u for u in users if u.email == args.email.lower()]
        if len(users) != 1:
            problem = "several accounts: add --email" if users else "no such account"
            print(f"error: {problem}", file=sys.stderr)
            return 1
        (user,) = users
        password = ask(f"New password for {user.email}: ")
        if not 8 <= len(password.encode()) <= 72:
            print("error: use 8 to 72 characters", file=sys.stderr)
            return 1
        if ask("Type it again: ") != password:
            print("error: the passwords don't match", file=sys.stderr)
            return 1
        user.password_hash = hash_password(password)
        session.commit()
    print("Password changed. Sign in with the new one.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
