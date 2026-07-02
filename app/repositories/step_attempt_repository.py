"""Repositorio de step_attempts: traza de cada intento de paso.

Base de la observabilidad y de las métricas (funnel, error rate por paso,
tiempos). Una fila por intento.
"""
from __future__ import annotations

from uuid import UUID

import asyncpg

from app.models.enums import Step, StepAttemptStatus


class StepAttemptRepository:
    async def start(
        self,
        conn: asyncpg.Connection,
        *,
        onboarding_id: UUID,
        paso: Step,
        intento: int,
    ) -> UUID:
        row = await conn.fetchrow(
            """
            INSERT INTO step_attempts (onboarding_id, paso, intento, estado)
            VALUES ($1, $2, $3, $4)
            RETURNING id
            """,
            onboarding_id,
            paso.value,
            intento,
            StepAttemptStatus.RUNNING.value,
        )
        return row["id"]

    async def finish(
        self,
        conn: asyncpg.Connection,
        attempt_id: UUID,
        *,
        estado: StepAttemptStatus,
        error: str | None = None,
    ) -> None:
        await conn.execute(
            """
            UPDATE step_attempts
            SET estado = $2, error = $3, finalizado = now()
            WHERE id = $1
            """,
            attempt_id,
            estado.value,
            error,
        )
