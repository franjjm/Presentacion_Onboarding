"""Enums del dominio.

Son el vocabulario del sistema: estados de onboarding, los 8 pasos y su tipo,
estados de job y de intento. Vivir acá (y no como strings sueltos) evita typos
y hace explícitas las transiciones válidas.
"""
from __future__ import annotations

from enum import Enum


class OnboardingState(str, Enum):
    PENDING = "pending"
    RUNNING = "running"
    ESPERANDO_INPUT = "esperando_input"
    PAUSED = "paused"
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELLED = "cancelled"  # extensión: terminal por acción "cancelar" de la API


class StepType(str, Enum):
    AUTOMATIC = "automatic"  # el worker lo ejecuta y encola el siguiente
    INPUT = "input"          # el worker hace el lado automático y suelta el job


class Step(str, Enum):
    IDENTITY_VERIFICATION = "identity_verification"
    EMAIL_CONFIRMATION = "email_confirmation"
    PHONE_VERIFICATION = "phone_verification"
    DOCUMENT_UPLOAD = "document_upload"
    SELFIE_CHECK = "selfie_check"
    RISK_SCORING = "risk_scoring"
    ACCOUNT_CREATION = "account_creation"
    WELCOME_KIT = "welcome_kit"


# Orden canónico de los 8 pasos y su tipo. La secuencia real de un onboarding
# se deriva filtrando por `pasos_habilitados` (ver Onboarding.step_sequence).
STEP_ORDER: list[Step] = [
    Step.IDENTITY_VERIFICATION,
    Step.EMAIL_CONFIRMATION,
    Step.PHONE_VERIFICATION,
    Step.DOCUMENT_UPLOAD,
    Step.SELFIE_CHECK,
    Step.RISK_SCORING,
    Step.ACCOUNT_CREATION,
    Step.WELCOME_KIT,
]

STEP_TYPE: dict[Step, StepType] = {
    Step.IDENTITY_VERIFICATION: StepType.AUTOMATIC,
    Step.EMAIL_CONFIRMATION: StepType.INPUT,
    Step.PHONE_VERIFICATION: StepType.INPUT,
    Step.DOCUMENT_UPLOAD: StepType.INPUT,
    Step.SELFIE_CHECK: StepType.INPUT,
    Step.RISK_SCORING: StepType.AUTOMATIC,
    Step.ACCOUNT_CREATION: StepType.AUTOMATIC,
    Step.WELCOME_KIT: StepType.AUTOMATIC,
}

# Pasos que no se pueden desactivar: el core del onboarding.
MANDATORY_STEPS: frozenset[Step] = frozenset(
    {Step.RISK_SCORING, Step.ACCOUNT_CREATION, Step.WELCOME_KIT}
)


class JobStatus(str, Enum):
    PENDING = "pending"    # esperando ser tomado
    RUNNING = "running"    # tomado por un worker (con lock)
    DONE = "done"          # paso completado
    FAILED = "failed"      # fallo recuperable, esperando retry (se re-pone pending)
    DEAD = "dead"          # agotó reintentos: dead-letter


class StepAttemptStatus(str, Enum):
    RUNNING = "running"
    SUCCESS = "success"
    FAILED = "failed"
    WAITING_INPUT = "waiting_input"


class RiskCategoria(str, Enum):
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"
