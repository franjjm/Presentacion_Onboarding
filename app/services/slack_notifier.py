"""Notificador de Slack (vía Incoming Webhook).

Detrás de una interfaz: si no hay webhook configurado, cae a NullNotifier que
sólo loguea — así el sistema de alertas es demostrable sin un Slack real.
"""
from __future__ import annotations

import logging
from typing import Protocol

import httpx

logger = logging.getLogger("onboarding.slack")


class Notifier(Protocol):
    async def send(self, text: str) -> None: ...


class SlackNotifier:
    def __init__(self, webhook_url: str) -> None:
        self._url = webhook_url

    async def send(self, text: str) -> None:
        try:
            async with httpx.AsyncClient(timeout=10) as client:
                resp = await client.post(self._url, json={"text": text})
                resp.raise_for_status()
            logger.info("slack_alert_sent", extra={"text": text})
        except Exception as exc:  # noqa: BLE001  no romper el loop por Slack caído
            logger.error("slack_alert_failed", extra={"text": text, "error": str(exc)})


class NullNotifier:
    """Sin webhook: deja la alerta en el log (igual de trazable)."""

    async def send(self, text: str) -> None:
        logger.warning("alert_fired_no_webhook", extra={"text": text})


def build_notifier(webhook_url: str | None) -> Notifier:
    return SlackNotifier(webhook_url) if webhook_url else NullNotifier()
