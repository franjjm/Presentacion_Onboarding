"""AlertService: evalúa reglas configurables contra las métricas y dispara a Slack.

Corre en un loop propio (push proactivo, distinto del pull REST y del SSE).
Cada regla tiene un **cooldown** anti-spam: aunque la condición siga true, no se
re-dispara hasta que pasa `cooldown_seg`.

Tipos de regla soportados (campo `tipo`):
  * dead_letter    → umbral = nº de jobs muertos. Dispara si cola.dead >= umbral.
  * error_rate     → umbral = fracción [0..1]. Dispara si algún paso supera esa
                     tasa de error (con un mínimo de intentos para evitar ruido).
  * high_risk_rate → umbral = fracción. Dispara si la proporción de alto riesgo
                     sobre el total scoreado supera el umbral.
"""
from __future__ import annotations

import asyncio
import logging
from datetime import datetime, timezone

import asyncpg

from app.config import Settings
from app.repositories.alert_rules_repository import AlertRule, AlertRulesRepository
from app.services.metrics_service import MetricsService
from app.services.slack_notifier import Notifier, build_notifier

logger = logging.getLogger("onboarding.alerts")

MIN_ATTEMPTS_FOR_ERROR_RATE = 10  # no alertar error rate con muestras chicas


class AlertService:
    def __init__(
        self,
        pool: asyncpg.Pool,
        *,
        metrics: MetricsService,
        rules_repo: AlertRulesRepository,
        settings: Settings,
    ) -> None:
        self._pool = pool
        self._metrics = metrics
        self._rules = rules_repo
        self._settings = settings
        self._default_notifier = build_notifier(settings.slack_webhook_url)

    async def evaluate_once(self) -> None:
        snapshot = await self._metrics.snapshot()
        now = datetime.now(timezone.utc)
        async with self._pool.acquire() as conn:
            rules = await self._rules.enabled_rules(conn)
            for rule in rules:
                if rule.en_cooldown(now):
                    continue
                message = self._check(rule, snapshot)
                if message is None:
                    continue
                notifier = self._notifier_for(rule)
                await notifier.send(message)
                await self._rules.mark_fired(conn, rule.id, now)
                logger.info("alert_fired", extra={"tipo": rule.tipo, "umbral": rule.umbral})

    def _notifier_for(self, rule: AlertRule) -> Notifier:
        if rule.canal_slack:
            return build_notifier(rule.canal_slack)
        return self._default_notifier

    def _check(self, rule: AlertRule, snapshot: dict) -> str | None:
        if rule.tipo == "dead_letter":
            dead = snapshot["cola"]["dead"]
            if dead >= rule.umbral:
                return f":rotating_light: dead-letter: {dead} jobs muertos (umbral {rule.umbral:g})"
            return None

        if rule.tipo == "error_rate":
            peor = None
            for paso in snapshot["por_paso"]:
                if paso["intentos"] >= MIN_ATTEMPTS_FOR_ERROR_RATE and paso["error_rate"] >= rule.umbral:
                    if peor is None or paso["error_rate"] > peor["error_rate"]:
                        peor = paso
            if peor is not None:
                return (
                    f":warning: error rate {peor['error_rate']:.0%} en '{peor['paso']}' "
                    f"({peor['fallidos']}/{peor['intentos']}, umbral {rule.umbral:.0%})"
                )
            return None

        if rule.tipo == "high_risk_rate":
            riesgo = snapshot["riesgo"]
            total = sum(riesgo.values())
            high = riesgo.get("high", 0)
            if total > 0 and (high / total) >= rule.umbral:
                return f":chart_with_upwards_trend: alto riesgo {high}/{total} ({high/total:.0%}, umbral {rule.umbral:.0%})"
            return None

        logger.warning("alert_rule_tipo_desconocido", extra={"tipo": rule.tipo})
        return None


class AlertScheduler:
    """Maneja el loop de alertas como una task asyncio (start/stop)."""

    def __init__(self, service: AlertService, *, interval: float) -> None:
        self._service = service
        self._interval = interval
        self._stop = asyncio.Event()
        self._task: asyncio.Task | None = None

    def start(self) -> None:
        self._task = asyncio.create_task(self._loop(), name="alert-scheduler")
        logger.info("alert_scheduler_started", extra={"interval": self._interval})

    async def stop(self) -> None:
        self._stop.set()
        if self._task:
            self._task.cancel()
            await asyncio.gather(self._task, return_exceptions=True)
            self._task = None

    async def _loop(self) -> None:
        while not self._stop.is_set():
            try:
                await self._service.evaluate_once()
            except asyncio.CancelledError:
                raise
            except Exception:
                logger.exception("alert_loop_error")
            await asyncio.sleep(self._interval)
