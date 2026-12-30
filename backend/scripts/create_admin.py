#!/usr/bin/env python3
"""Create or reset an administrator in the control plane database.

Usage:
    .venv/bin/python backend/scripts/create_admin.py --username admin
    ADMIN_PASSWORD=... .venv/bin/python backend/scripts/create_admin.py --username admin
    .venv/bin/python backend/scripts/create_admin.py --username admin --update
"""

import argparse
import getpass
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app import models  # noqa: E402
from app.database import SessionLocal  # noqa: E402
from app.utils.security import hash_password  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(description="Create a control plane admin user")
    parser.add_argument("--username", default="admin")
    parser.add_argument(
        "--update",
        action="store_true",
        help="Reset password for an existing user",
    )
    args = parser.parse_args()

    password = os.environ.get("ADMIN_PASSWORD")
    if password is None:
        password = getpass.getpass("Password: ")
        confirm = getpass.getpass("Repeat password: ")
        if password != confirm:
            print("Passwords do not match", file=sys.stderr)
            return 1
    if len(password) < 8:
        print("Password must be at least 8 characters", file=sys.stderr)
        return 1

    with SessionLocal() as session:
        user = (
            session.query(models.User)
            .filter(models.User.username == args.username)
            .first()
        )
        if user and not args.update:
            print(
                f"User {args.username!r} already exists; use --update to reset password",
                file=sys.stderr,
            )
            return 1
        if user:
            user.password_hash = hash_password(password)
            user.is_admin = True
        else:
            session.add(
                models.User(
                    username=args.username,
                    password_hash=hash_password(password),
                    is_admin=True,
                )
            )
        session.commit()
    action = "updated" if user else "created"
    print(f"Admin user {args.username!r} {action}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
