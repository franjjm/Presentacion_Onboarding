"""Handlers de los 8 pasos.

Cada handler ejecuta el **lado automático** del paso y devuelve un StepResult:
  * CONTINUE   → el paso terminó; el motor encola el siguiente.
  * WAIT_INPUT → es un paso de input: ya se hizo lo automático (mandar mail/OTP);
                 el onboarding queda `esperando_input` y el job se suelta. El
                 siguiente job lo encola la API cuando llega el dato del usuario.

Los pasos 1-5 son mocks (no se levantan servicios reales). Cada handler debe ser
**idempotente**: reintentarlo no duplica efectos (no crea dos cuentas, etc.).
"""
from __future__ import annotations

import logging
import secrets
from dataclasses import dataclass
from enum import Enum
from typing import Awaitable, Callable

import asyncpg

from app.models.enums import Step
from app.models.onboarding import Onboarding
from app.repositories.onboarding_repository import OnboardingRepository
from app.services.email_sender import EmailSender
from app.services.risk_scorer import RiskScorer

logger = logging.getLogger("onboarding.steps")


class StepResult(Enum):
    CONTINUE = "continue"
    WAIT_INPUT = "wait_input"


@dataclass
class StepContext:
    onboarding: Onboarding
    conn: asyncpg.Connection
    onboarding_repo: OnboardingRepository
    scorer: RiskScorer
    email_sender: EmailSender
    log_ctx: dict  # correlation_id, paso, intento, job_id — para logs


StepHandler = Callable[[StepContext], Awaitable[StepResult]]


# --- Pasos automáticos -------------------------------------------------------

async def _identity_verification(ctx: StepContext) -> StepResult:
    # Mock RENAPER: valida DNI/CUIT. En real iría detrás de una interfaz aparte.
    logger.info("identity_verified_mock", extra={**ctx.log_ctx, "cuit": ctx.onboarding.cuit})
    return StepResult.CONTINUE


async def _risk_scoring(ctx: StepContext) -> StepResult:
    rs = await ctx.scorer.score(ctx.onboarding.cuit)
    await ctx.onboarding_repo.set_risk(ctx.conn, ctx.onboarding.id, rs.score, rs.categoria)
    logger.info(
        "risk_scored",
        extra={**ctx.log_ctx, "score": rs.score, "categoria": rs.categoria.value},
    )
    return StepResult.CONTINUE


async def _account_creation(ctx: StepContext) -> StepResult:
    # Idempotencia: si ya hay CBU, la cuenta ya se creó en un intento previo.
    if ctx.onboarding.cbu:
        logger.info("account_creation_skipped_already_done", extra={**ctx.log_ctx, "cbu": ctx.onboarding.cbu})
        return StepResult.CONTINUE
    cbu = _derive_cbu(ctx.onboarding)
    await ctx.onboarding_repo.set_cbu(ctx.conn, ctx.onboarding.id, cbu)
    logger.info("account_created", extra={**ctx.log_ctx, "cbu": cbu})
    return StepResult.CONTINUE


async def _welcome_kit(ctx: StepContext) -> StepResult:
    # Mock: mail de bienvenida + tarjeta. Idempotente (mandar de nuevo no rompe).
    logger.info("welcome_kit_sent_mock", extra={**ctx.log_ctx})
    return StepResult.CONTINUE


# --- Pasos de input ----------------------------------------------------------
# Hacen el lado automático (mandar mail/OTP) y sueltan el job esperando el dato.

async def _email_confirmation(ctx: StepContext) -> StepResult:
    """Manda un mail con un código y deja el onboarding esperando ese código.

    Idempotente: si ya se emitió un código (reintento o reanudación), se reusa el
    mismo en vez de generar otro. El código se persiste antes de mandar el mail.
    """
    ob = ctx.onboarding
    code = ob.email_code or f"{secrets.randbelow(1_000_000):06d}"
    if ob.email_code is None:
        await ctx.onboarding_repo.set_email_code(ctx.conn, ob.id, code)
    if ob.email:
        await ctx.email_sender.send(
            to=ob.email,
            subject="Tu código de verificación",
            html=f"<p>Tu código de verificación es <strong>{code}</strong>.</p>",
        )
    # Logueamos el código para que la demo sea testeable sin abrir el inbox.
    logger.info("confirmation_email_sent", extra={**ctx.log_ctx, "email": ob.email, "code": code})
    return StepResult.WAIT_INPUT


async def _phone_verification(ctx: StepContext) -> StepResult:
    logger.info("otp_sent_mock", extra={**ctx.log_ctx, "telefono": ctx.onboarding.telefono})
    return StepResult.WAIT_INPUT


async def _document_upload(ctx: StepContext) -> StepResult:
    logger.info("awaiting_document_upload", extra={**ctx.log_ctx})
    return StepResult.WAIT_INPUT


async def _selfie_check(ctx: StepContext) -> StepResult:
    logger.info("awaiting_selfie", extra={**ctx.log_ctx})
    return StepResult.WAIT_INPUT


def _derive_cbu(onboarding: Onboarding) -> str:
    """CBU/CVU determinístico desde el id del onboarding (mock, 22 dígitos)."""
    digits = "".join(c for c in onboarding.id.hex if c.isdigit())
    return (digits + "0" * 22)[:22]


STEP_HANDLERS: dict[Step, StepHandler] = {
    Step.IDENTITY_VERIFICATION: _identity_verification,
    Step.EMAIL_CONFIRMATION: _email_confirmation,
    Step.PHONE_VERIFICATION: _phone_verification,
    Step.DOCUMENT_UPLOAD: _document_upload,
    Step.SELFIE_CHECK: _selfie_check,
    Step.RISK_SCORING: _risk_scoring,
    Step.ACCOUNT_CREATION: _account_creation,
    Step.WELCOME_KIT: _welcome_kit,
}
