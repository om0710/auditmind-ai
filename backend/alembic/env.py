"""Migrations run as the schema owner (MIGRATION_DATABASE_URL), never as the app role."""

import asyncio
import os

from sqlalchemy.ext.asyncio import create_async_engine

from alembic import context


def _run(connection) -> None:
    context.configure(connection=connection)
    with context.begin_transaction():
        context.run_migrations()


async def _main() -> None:
    engine = create_async_engine(os.environ["MIGRATION_DATABASE_URL"])
    async with engine.connect() as connection:
        await connection.run_sync(_run)
        await connection.commit()
    await engine.dispose()


asyncio.run(_main())
