"""Tests del evaluador de alertas (lógica pura, sin DB ni Slack)."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

from app.config import Settings
from app.repositories.alert_rules_repository import AlertRule
from app.services.alert_service import AlertService


def _rule(tipo: str, umbral: float, cooldown: int = 300, last_fired=None) -> AlertRule:
    import uuid

    return AlertRule(
        id=uuid.uuid4(),
        tipo=tipo,
        umbral=umbral,
        canal_slack=None,
        cooldown_seg=cooldown,
        last_fired_at=last_fired,
        enabled=True,
    )


def _service() -> AlertService:
    # No se usa el pool en _check; pasamos None y construimos lo mínimo.
    return AlertService.__new__(AlertService)  # sin __init__: sólo probamos _check


def _snapshot(*, dead=0, por_paso=None, riesgo=None) -> dict:
    return {
        "cola": {"pending": 0, "running": 0, "dead": dead},
        "por_paso": por_paso or [],
        "riesgo": riesgo or {},
    }


def test_dead_letter_fires_when_threshold_reached():
    svc = _service()
    snap = _snapshot(dead=2)
    assert svc._check(_rule("dead_letter", 1), snap) is not None


def test_dead_letter_silent_below_threshold():
    svc = _service()
    assert svc._check(_rule("dead_letter", 1), _snapshot(dead=0)) is None


def test_error_rate_needs_minimum_sample():
    svc = _service()
    # 1 de 2 falló = 50% pero muestra < mínimo => no dispara.
    por_paso = [{"paso": "risk_scoring", "intentos": 2, "fallidos": 1, "error_rate": 0.5}]
    assert svc._check(_rule("error_rate", 0.2), _snapshot(por_paso=por_paso)) is None


def test_error_rate_fires_with_enough_sample():
    svc = _service()
    por_paso = [{"paso": "risk_scoring", "intentos": 20, "fallidos": 8, "error_rate": 0.4}]
    assert svc._check(_rule("error_rate", 0.2), _snapshot(por_paso=por_paso)) is not None


def test_high_risk_rate():
    svc = _service()
    riesgo = {"low": 1, "medium": 1, "high": 8}  # 80% high
    assert svc._check(_rule("high_risk_rate", 0.5), _snapshot(riesgo=riesgo)) is not None
    assert svc._check(_rule("high_risk_rate", 0.9), _snapshot(riesgo=riesgo)) is None


def test_cooldown_blocks_refire():
    now = datetime.now(timezone.utc)
    recien = _rule("dead_letter", 1, cooldown=300, last_fired=now - timedelta(seconds=60))
    viejo = _rule("dead_letter", 1, cooldown=300, last_fired=now - timedelta(seconds=600))
    assert recien.en_cooldown(now) is True   # 60s < 300s => en cooldown
    assert viejo.en_cooldown(now) is False   # 600s > 300s => puede re-disparar
