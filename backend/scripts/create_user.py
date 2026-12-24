"""
Create or update a FiscalFutures user.

Usage:
    python scripts/create_user.py <username>                 # viewer, prompts for password
    python scripts/create_user.py <username> --admin         # admin, prompts for password
    python scripts/create_user.py <username> <password>      # viewer with given password
    python scripts/create_user.py <username> <password> --admin

If the user already exists:
    - Password is updated only if provided on the command line
    - --admin flag always updates the admin status
"""

import argparse
import asyncio
import getpass
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

from sqlalchemy import select

from app.core.security import hash_password
from app.database import AsyncSessionLocal, Base, engine
from app.models.auth import User
import app.models.signals  # noqa: F401


async def run(username: str, password: str | None, is_admin: bool) -> None:
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    async with AsyncSessionLocal() as db:
        result = await db.execute(select(User).where(User.username == username))
        user = result.scalar_one_or_none()

        if user:
            changed = []
            if password:
                user.hashed_password = hash_password(password)
                changed.append("password")
            if user.is_admin != is_admin:
                user.is_admin = is_admin
                changed.append(f"admin={'yes' if is_admin else 'no'}")
            if changed:
                print(f"Updated '{username}': {', '.join(changed)}")
            else:
                print(f"No changes for '{username}' (user already exists with same settings)")
        else:
            if not password:
                password = getpass.getpass(f"Password for '{username}': ")
            if not password:
                print("Password cannot be empty")
                sys.exit(1)
            db.add(User(
                username=username,
                hashed_password=hash_password(password),
                is_admin=is_admin,
            ))
            role = "admin" if is_admin else "viewer"
            print(f"Created {role} '{username}'")

        await db.commit()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Manage FiscalFutures users")
    parser.add_argument("username", help="Username")
    parser.add_argument("password", nargs="?", default=None, help="Password (prompted if omitted for new users)")
    parser.add_argument("--admin", action="store_true", help="Grant admin privileges")
    args = parser.parse_args()

    asyncio.run(run(args.username, args.password, args.admin))
