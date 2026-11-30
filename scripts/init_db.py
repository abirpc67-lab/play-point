"""PLAY POINT — initialise the database.

Creates all tables, the 5 roles + permissions, and bootstrap super admins
from ADMIN_IDS. Safe to run repeatedly (idempotent).

Usage:
    python scripts/init_db.py
"""
from __future__ import annotations

import asyncio
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.config import get_settings
from app.database import close_db, get_session_factory, init_db
from app.services import admin as admin_svc


async def main() -> None:
    settings = get_settings()
    print(f"Database: {settings.database_url}")
    await init_db()
    session_factory = get_session_factory()
    async with session_factory() as session:
        await admin_svc.ensure_roles_exist(session)
        for tid in sorted(settings.admin_ids):
            await admin_svc.bootstrap_super_admin(session, tid)
            print(f"Super admin ready: {tid}")
    await close_db()
    print("Done. Database initialised.")


if __name__ == "__main__":
    asyncio.run(main())
