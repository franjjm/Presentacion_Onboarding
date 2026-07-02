"""JobQueue: la cola de trabajo sobre Postgres.

Acá vive la concurrencia y la resiliencia:
  * `claim` toma el próximo job con FOR UPDATE SKIP LOCKED → N workers no se
    pisan ni bloquean entre sí.
  * `enqueue` se apoya en el índice único parcial (un job vivo por onboarding).
  * `reap_stale` recupera jobs cuyo worker murió (lock vencido).
"""
from __future__ import annotations

from datetime import datetime
from uuid import UUID

import asyncpg

from app.models.enums import JobStatus, Step
from app.models.job import Job


def _row_to_job(row: asyncpg.Record) -> Job:
    return Job(
        id=row["id"],
        onboarding_id=row["onboarding_id"],
        paso=Step(row["paso"]),
        estado=JobStatus(row["estado"]),
        intentos=row["intentos"],
        max_intentos=row["max_intentos"],
        run_at=row["run_at"],
        locked_until=row["locked_until"],
        locked_by=row["locked_by"],
        last_error=row["last_error"],
        created_at=row["created_at"],
        updated_at=row["updated_at"],
    )


class JobQueue:
    async def enqueue(
        self,
        conn: asyncpg.Connection,
        *,
        onboarding_id: UUID,
        paso: Step,
        max_intentos: int,
        run_at: datetime | None = None,
    ) -> Job:
        """Encola un job. El índice único parcial garantiza no duplicar el job vivo.

        Se llama dentro de la misma transacción que cierra el job anterior, así
        nunca hay dos jobs vivos para el mismo onboarding.
        """
        row = await conn.fetchrow(
            """
            INSERT INTO jobs (onboarding_id, paso, estado, max_intentos, run_at)
            VALUES ($1, $2, 'pending', $3, COALESCE($4, now()))
            RETURNING *
            """,
            onboarding_id,
            paso.value,
            max_intentos,
            run_at,
        )
        return _row_to_job(row)

    async def claim(
        self,
        conn: asyncpg.Connection,
        *,
        worker_id: str,
        lock_timeout: float,
    ) -> Job | None:
        """Toma atómicamente el próximo job elegible (SKIP LOCKED).

        Marca running, incrementa intentos y fija `locked_until` (si el worker
        muere, el reaper lo recupera pasado ese plazo).
        """
        row = await conn.fetchrow(
            """
            UPDATE jobs
            SET estado = 'running',
                intentos = intentos + 1,
                locked_by = $1,
                locked_until = now() + make_interval(secs => $2::double precision),
                updated_at = now()
            WHERE id = (
                SELECT id FROM jobs
                WHERE estado = 'pending' AND run_at <= now()
                ORDER BY run_at
                FOR UPDATE SKIP LOCKED
                LIMIT 1
            )
            RETURNING *
            """,
            worker_id,
            lock_timeout,
        )
        return _row_to_job(row) if row else None

    async def complete(self, conn: asyncpg.Connection, job_id: UUID) -> None:
        await conn.execute(
            "UPDATE jobs SET estado = 'done', locked_until = NULL, updated_at = now() WHERE id = $1",
            job_id,
        )

    async def fail_retry(
        self,
        conn: asyncpg.Connection,
        job_id: UUID,
        *,
        error: str,
        run_at: datetime,
    ) -> None:
        """Fallo recuperable: vuelve a pending con backoff (run_at futuro)."""
        await conn.execute(
            """
            UPDATE jobs
            SET estado = 'pending', last_error = $2, run_at = $3,
                locked_until = NULL, locked_by = NULL, updated_at = now()
            WHERE id = $1
            """,
            job_id,
            error,
            run_at,
        )

    async def mark_dead(self, conn: asyncpg.Connection, job_id: UUID, error: str) -> None:
        """Agotó reintentos: dead-letter."""
        await conn.execute(
            "UPDATE jobs SET estado = 'dead', last_error = $2, locked_until = NULL, updated_at = now() WHERE id = $1",
            job_id,
            error,
        )

    async def reap_stale(self, conn: asyncpg.Connection) -> int:
        """Devuelve a pending los jobs running cuyo lock venció (worker muerto).

        Devuelve cuántos recuperó (para loguear/alertar).
        """
        result = await conn.execute(
            """
            UPDATE jobs
            SET estado = 'pending', locked_until = NULL, locked_by = NULL, updated_at = now()
            WHERE estado = 'running' AND locked_until < now()
            """
        )
        # asyncpg devuelve "UPDATE <n>"
        return int(result.split()[-1])
