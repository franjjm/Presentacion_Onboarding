"""Entidad de dominio StepAttempt.

Es traza (observabilidad) + base de métricas: un registro por cada vez que un
worker intenta ejecutar un paso, con su resultado y tiempos.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from uuid import UUID

from app.models.enums import Step, StepAttemptStatus


@dataclass
class StepAttempt:
    id: UUID
    onboarding_id: UUID
    paso: Step
    intento: int
    estado: StepAttemptStatus
    error: str | None
    iniciado: datetime
    finalizado: datetime | None = None
