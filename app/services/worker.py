"""Pool de workers asyncio + reaper.

Cada worker hace un loop: toma un job (claim con SKIP LOCKED) y lo procesa
(un paso). N workers corren en paralelo sin pisarse. El reaper recupera jobs
cuyo worker murió (lock vencido) devolviéndolos a la cola.

Estado siempre en la DB: si el proceso entero cae, al reiniciar los jobs siguen
ahí y se reanudan solos.
"""
from __future__ import annotations

import asyncio
import logging

import asyncpg

from app.config import Settings
from app.repositories.job_queue import JobQueue
from app.services.onboarding_service import OnboardingService

logger = logging.getLogger("onboarding.worker")


class WorkerPool:
    def __init__(
        self,
        pool: asyncpg.Pool,
        *,
        service: OnboardingService,
        job_queue: JobQueue,
        settings: Settings,
    ) -> None:
        self._pool = pool
        self._service = service
        self._jobs = job_queue
        self._settings = settings
        self._stop = asyncio.Event()
        self._tasks: list[asyncio.Task] = []
        # El lock debe durar más que el timeout del paso, para que el reaper no
        # reclame un job que todavía se está procesando legítimamente.
        self._lock_ttl = settings.step_timeout + 10.0

    def start(self) -> None:
        for i in range(self._settings.worker_count):
            self._tasks.append(asyncio.create_task(self._worker_loop(f"worker-{i}"), name=f"worker-{i}"))
        self._tasks.append(asyncio.create_task(self._reaper_loop(), name="reaper"))
        logger.info("worker_pool_started", extra={"workers": self._settings.worker_count})

    async def stop(self) -> None:
        self._stop.set()
        for t in self._tasks:
            t.cancel()
        await asyncio.gather(*self._tasks, return_exceptions=True)
        self._tasks.clear()
        logger.info("worker_pool_stopped")

    async def _worker_loop(self, worker_id: str) -> None:
        while not self._stop.is_set():
            try:
                async with self._pool.acquire() as conn:
                    job = await self._jobs.claim(
                        conn, worker_id=worker_id, lock_timeout=self._lock_ttl
                    )
                if job is None:
                    await asyncio.sleep(self._settings.worker_idle_sleep)
                    continue
                await self._service.process_job(job)
            except asyncio.CancelledError:
                raise
            except Exception:  # nunca matar el loop por un job
                logger.exception("worker_loop_error", extra={"worker": worker_id})
                await asyncio.sleep(self._settings.worker_idle_sleep)

    async def _reaper_loop(self) -> None:
        while not self._stop.is_set():
            try:
                async with self._pool.acquire() as conn:
                    recovered = await self._jobs.reap_stale(conn)
                if recovered:
                    logger.warning("reaped_stale_jobs", extra={"count": recovered})
            except asyncio.CancelledError:
                raise
            except Exception:
                logger.exception("reaper_loop_error")
            await asyncio.sleep(self._settings.reaper_interval)
