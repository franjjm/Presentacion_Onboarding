"""Value objects de riesgo.

La categoría (low/medium/high) es **derivada** del score contra umbrales
configurables — NO se modela el nivel como subclase. Las tres categorías
continúan hacia la creación de cuenta; el riesgo se guarda como dato, no frena.
"""
from __future__ import annotations

import hashlib
from dataclasses import dataclass

from app.models.enums import RiskCategoria


def score_for_cuit(cuit: str) -> int:
    """Score determinístico por CUIT: sha256(cuit) % 101 → 0..100.

    Determinístico = reintentar el paso da el mismo score (idempotencia).
    """
    digest = hashlib.sha256(cuit.encode("utf-8")).hexdigest()
    return int(digest, 16) % 101


def categoria_for_score(score: int, threshold_low: int, threshold_high: int) -> RiskCategoria:
    """Deriva la categoría del score contra umbrales.

    Score alto = buen perfil = riesgo bajo; score bajo = riesgo alto.

    score <= low            -> HIGH
    low < score < high      -> MEDIUM
    score >= high           -> LOW
    """
    if score <= threshold_low:
        return RiskCategoria.HIGH
    if score >= threshold_high:
        return RiskCategoria.LOW
    return RiskCategoria.MEDIUM


@dataclass(frozen=True)
class RiskScore:
    score: int
    categoria: RiskCategoria

    @classmethod
    def evaluate(cls, cuit: str, threshold_low: int, threshold_high: int) -> "RiskScore":
        score = score_for_cuit(cuit)
        return cls(score=score, categoria=categoria_for_score(score, threshold_low, threshold_high))
