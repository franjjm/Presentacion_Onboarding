"""Envío de emails (vía Resend).

Mismo patrón que el notificador de Slack (slack_notifier): detrás de una
interfaz, con un fallback mock si no hay API key configurada — así el paso de
confirmación de email es demostrable sin un Resend real (el código queda en el
log, igual de trazable).
"""
from __future__ import annotations

import logging
from typing import Protocol

import httpx

logger = logging.getLogger("onboarding.email")

RESEND_ENDPOINT = "https://api.resend.com/emails"


class EmailSender(Protocol):
    async def send(self, *, to: str, subject: str, html: str) -> None: ...


class ResendEmailSender:
    """Manda el mail por la API de Resend (POST con Authorization: Bearer)."""

    def __init__(self, api_key: str, email_from: str) -> None:
        self._api_key = api_key
        self._from = email_from

    async def send(self, *, to: str, subject: str, html: str) -> None:
        # Si Resend falla lo dejamos propagar: el paso se reintenta con backoff
        # (es un efecto requerido del paso, no algo best-effort como una alerta).
        async with httpx.AsyncClient(timeout=10) as client:
            resp = await client.post(
                RESEND_ENDPOINT,
                headers={"Authorization": f"Bearer {self._api_key}"},
                json={"from": self._from, "to": [to], "subject": subject, "html": html},
            )
            resp.raise_for_status()
        logger.info("email_sent", extra={"to": to, "subject": subject})


class MockEmailSender:
    """Sin API key: deja el mail en el log (igual de trazable para la demo)."""

    async def send(self, *, to: str, subject: str, html: str) -> None:
        logger.warning("email_sent_mock", extra={"to": to, "subject": subject, "html": html})


def build_email_sender(api_key: str | None, email_from: str) -> EmailSender:
    return ResendEmailSender(api_key, email_from) if api_key else MockEmailSender()
