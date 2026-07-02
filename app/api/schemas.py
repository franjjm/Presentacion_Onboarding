"""Esquemas Pydantic de la API (request/response).

Capa de borde: traduce entre JSON y el dominio. No tiene lógica.
"""
from __future__ import annotations

from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, Field

from app.models.enums import OnboardingState, RiskCategoria, Step
from app.models.onboarding import Onboarding


class StartOnboardingRequest(BaseModel):
    cuit: str = Field(..., min_length=1, examples=["20123456789"])
    # Pasos opcionales a habilitar. None = todos. Los obligatorios se agregan
    # siempre (risk_scoring, account_creation, welcome_kit).
    pasos_habilitados: list[Step] | None = None
    email: str | None = None
    telefono: str | None = None


class SubmitInputRequest(BaseModel):
    paso: Step
    email: str | None = None
    telefono: str | None = None
    codigo: str | None = None  # código de verificación para email_confirmation


class OnboardingResponse(BaseModel):
    id: UUID
    cuit: str
    estado: OnboardingState
    paso_actual: Step | None
    pasos_habilitados: list[Step]
    risk_score: int | None
    risk_categoria: RiskCategoria | None
    cbu: str | None
    email: str | None
    telefono: str | None
    created_at: datetime | None
    updated_at: datetime | None

    @classmethod
    def from_domain_list(cls, obs: list[Onboarding]) -> list["OnboardingResponse"]:
        return [cls.from_domain(o) for o in obs]

    @classmethod
    def from_domain(cls, ob: Onboarding) -> "OnboardingResponse":
        return cls(
            id=ob.id,
            cuit=ob.cuit,
            estado=ob.estado,
            paso_actual=ob.paso_actual,
            pasos_habilitados=ob.pasos_habilitados,
            risk_score=ob.risk_score,
            risk_categoria=ob.risk_categoria,
            cbu=ob.cbu,
            email=ob.email,
            telefono=ob.telefono,
            created_at=ob.created_at,
            updated_at=ob.updated_at,
        )


class OnboardingListResponse(BaseModel):
    items: list[OnboardingResponse]
    total: int
