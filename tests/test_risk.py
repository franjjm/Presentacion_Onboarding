"""Tests de la derivación de categoría de riesgo.

Semántica del negocio: el score es un perfil 0..100 donde **más alto es mejor**.
Score alto ⇒ riesgo bajo (LOW); score bajo ⇒ riesgo alto (HIGH).
"""
from __future__ import annotations

import pytest

from app.models.enums import RiskCategoria
from app.models.risk import categoria_for_score

LOW, HIGH = 33, 66


@pytest.mark.parametrize(
    ("score", "esperado"),
    [
        (0, RiskCategoria.HIGH),
        (29, RiskCategoria.HIGH),     # <30 => riesgo alto
        (33, RiskCategoria.HIGH),     # borde inferior inclusive
        (34, RiskCategoria.MEDIUM),
        (50, RiskCategoria.MEDIUM),
        (65, RiskCategoria.MEDIUM),
        (66, RiskCategoria.LOW),      # borde superior inclusive
        (77, RiskCategoria.LOW),      # score alto => riesgo bajo
        (100, RiskCategoria.LOW),
    ],
)
def test_categoria_for_score(score: int, esperado: RiskCategoria) -> None:
    assert categoria_for_score(score, LOW, HIGH) == esperado
