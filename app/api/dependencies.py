"""Inyección de dependencias para los routers.

El service se construye una vez en el lifespan y se cuelga de app.state; acá
sólo lo recuperamos. Mantiene los routers finos (sin saber cómo se arma nada).
"""
from __future__ import annotations

from fastapi import Request

from app.services.onboarding_service import OnboardingService


def get_service(request: Request) -> OnboardingService:
    return request.app.state.service
