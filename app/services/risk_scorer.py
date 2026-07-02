"""RiskScorer: cómo se calcula el riesgo de un onboarding.

Detrás de una interfaz (seam) para poder cambiar la fuente sin tocar el motor.
Hoy: MockRiskScorer determinístico por CUIT. Mañana: BcraRiskScorer /
NosisRiskScorer contra servicios reales (mismo contrato).
"""
from __future__ import annotations

from typing import Protocol

from app.models.risk import RiskScore


class RiskScorer(Protocol):
    async def score(self, cuit: str) -> RiskScore: ...


class MockRiskScorer:
    """Score determinístico por CUIT (`sha256(cuit) % 101`).

    Determinístico ⇒ reintentar el paso no cambia el resultado (idempotencia).
    Los umbrales se inyectan para que sean configurables en runtime.
    """

    def __init__(self, threshold_low: int, threshold_high: int) -> None:
        self._low = threshold_low
        self._high = threshold_high

    async def score(self, cuit: str) -> RiskScore:
        return RiskScore.evaluate(cuit, self._low, self._high)
