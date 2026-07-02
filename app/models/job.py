"""Entidad de dominio Job.

Un job = "avanzar este onboarding un paso" (NO un onboarding entero). Es la
unidad de la cola y la base de la resiliencia: estado, intentos y locks viven
en la DB, nunca en memoria.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from uuid import UUID

from app.models.enums import JobStatus, Step


@dataclass
class Job:
    id: UUID
    onboarding_id: UUID
    paso: Step
    estado: JobStatus
    intentos: int
    max_intentos: int
    run_at: datetime
    locked_until: datetime | None
    locked_by: str | None
    last_error: str | None
    created_at: datetime | None = None
    updated_at: datetime | None = None

    def next_backoff_seconds(self, base: float, factor: float) -> float:
        """Backoff exponencial para el próximo reintento.

        Usa `intentos` ya incrementado (cantidad de intentos consumidos):
        delay = base * factor**(intentos-1). Ej base=1, factor=2 → 1, 2, 4...
        """
        exponent = max(self.intentos - 1, 0)
        return base * (factor ** exponent)
