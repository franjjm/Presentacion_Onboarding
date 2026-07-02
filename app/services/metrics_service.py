"""MetricsService: expone snapshots de métricas para REST y SSE.

REST = pull (el cliente pide). SSE = push (el dashboard recibe snapshots
periódicos sin pollear). Misma fuente de verdad: MetricsRepository.
"""
from __future__ import annotations

import asyncpg

from app.repositories.metrics_repository import MetricsRepository


class MetricsService:
    def __init__(self, pool: asyncpg.Pool, *, repo: MetricsRepository) -> None:
        self._pool = pool
        self._repo = repo

    async def snapshot(self) -> dict:
        async with self._pool.acquire() as conn:
            return await self._repo.snapshot(conn)
