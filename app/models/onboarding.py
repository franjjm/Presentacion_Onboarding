"""Entidad de dominio Onboarding.

Sin SQL ni I/O: sólo el estado del onboarding y las reglas que sólo dependen
de ese estado (qué pasos corren, cuál es el siguiente). La persistencia la
maneja el repositorio; el avance de pasos, el service.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from uuid import UUID

from app.models.enums import (
    MANDATORY_STEPS,
    STEP_ORDER,
    OnboardingState,
    RiskCategoria,
    Step,
)


@dataclass
class Onboarding:
    id: UUID
    cuit: str
    estado: OnboardingState
    paso_actual: Step | None
    pasos_habilitados: list[Step]
    risk_score: int | None = None
    risk_categoria: RiskCategoria | None = None
    # datos persistidos por pasos (guardan idempotencia): cuenta creada, etc.
    cbu: str | None = None
    email: str | None = None
    telefono: str | None = None
    email_code: str | None = None  # código de verificación emitido en email_confirmation
    created_at: datetime | None = None
    updated_at: datetime | None = None
    metadata: dict = field(default_factory=dict)

    def step_sequence(self) -> list[Step]:
        """Secuencia real de pasos: orden canónico filtrado por habilitados.

        Los obligatorios siempre están aunque no se hayan pedido explícitamente.
        """
        habilitados = set(self.pasos_habilitados) | MANDATORY_STEPS
        return [s for s in STEP_ORDER if s in habilitados]

    def first_step(self) -> Step:
        return self.step_sequence()[0]

    def next_step(self, after: Step) -> Step | None:
        """Paso siguiente a `after` en la secuencia, o None si era el último."""
        seq = self.step_sequence()
        idx = seq.index(after)
        return seq[idx + 1] if idx + 1 < len(seq) else None

    @staticmethod
    def normalize_enabled(pasos: list[Step] | None) -> list[Step]:
        """Normaliza la lista de pasos habilitados al iniciar un onboarding.

        Si no se especifica nada, se habilitan todos. Los obligatorios se
        agregan siempre. Se devuelve en orden canónico.
        """
        if pasos is None:
            seleccion = set(STEP_ORDER)
        else:
            seleccion = set(pasos)
        seleccion |= MANDATORY_STEPS
        return [s for s in STEP_ORDER if s in seleccion]
