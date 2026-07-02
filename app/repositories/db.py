"""Pool de conexiones a Postgres + runner de migraciones.

Único punto de entrada a la base. El resto de los repositorios reciben una
conexión o el pool; no abren conexiones por su cuenta.
"""
from __future__ import annotations

import logging
from pathlib import Path

import asyncpg

from app.config import settings

logger = logging.getLogger("onboarding.db")

MIGRATIONS_DIR = Path(__file__).parent / "migrations"


class Database:
    """Envuelve el pool asyncpg y expone el ciclo de vida."""

    def __init__(self, dsn: str) -> None:
        self._dsn = dsn
        self.pool: asyncpg.Pool | None = None

    async def connect(self) -> None:
        # asyncpg no entiende el esquema "postgresql+asyncpg"; usa DSN plano.
        dsn = self._dsn.replace("postgresql+asyncpg://", "postgresql://")
        self.pool = await asyncpg.create_pool(
            dsn,
            min_size=settings.db_pool_min,
            max_size=settings.db_pool_max,
        )
        logger.info("db_pool_connected", extra={"min": settings.db_pool_min, "max": settings.db_pool_max})

    async def disconnect(self) -> None:
        if self.pool is not None:
            await self.pool.close()
            self.pool = None

    async def run_migrations(self) -> None:
        """Aplica migraciones .sql no aplicadas, en orden, idempotentemente."""
        assert self.pool is not None, "connect() antes de migrar"
        async with self.pool.acquire() as conn:
            await conn.execute(
                """
                CREATE TABLE IF NOT EXISTS schema_migrations (
                    version    TEXT PRIMARY KEY,
                    applied_at TIMESTAMPTZ NOT NULL DEFAULT now()
                )
                """
            )
            applied = {
                r["version"]
                for r in await conn.fetch("SELECT version FROM schema_migrations")
            }
            files = sorted(MIGRATIONS_DIR.glob("*.sql"), key=lambda p: p.name)
            for path in files:
                version = path.stem
                if version in applied:
                    continue
                sql = path.read_text(encoding="utf-8")
                async with conn.transaction():
                    await conn.execute(sql)
                    await conn.execute(
                        "INSERT INTO schema_migrations (version) VALUES ($1)", version
                    )
                logger.info("migration_applied", extra={"version": version})


# Instancia global, inicializada en el lifespan de la app.
database = Database(settings.database_url)


def get_pool() -> asyncpg.Pool:
    assert database.pool is not None, "el pool no está inicializado"
    return database.pool
