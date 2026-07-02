"""Routers FastAPI: capa fina sobre OnboardingService.

REST = pull (el cliente pide estado/acciones). El tiempo real (SSE) y las
alertas a Slack se agregan aparte. Acá no hay lógica de negocio: sólo validar
entrada, llamar al service y mapear errores a HTTP.
"""
from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, status

from app.api.dependencies import get_service
from app.api.schemas import (
    OnboardingListResponse,
    OnboardingResponse,
    StartOnboardingRequest,
    SubmitInputRequest,
)
from app.models.enums import OnboardingState, Step
from app.services.onboarding_service import OnboardingError, OnboardingService

router = APIRouter(prefix="/onboardings", tags=["onboardings"])


def _handle(exc: OnboardingError) -> HTTPException:
    msg = str(exc)
    code = status.HTTP_404_NOT_FOUND if "inexistente" in msg else status.HTTP_409_CONFLICT
    return HTTPException(status_code=code, detail=msg)


@router.post("", response_model=OnboardingResponse, status_code=status.HTTP_201_CREATED)
async def start_onboarding(
    body: StartOnboardingRequest,
    service: OnboardingService = Depends(get_service),
) -> OnboardingResponse:
    """Inicia un onboarding: crea el registro, encola el primer job y responde ya."""
    ob = await service.start(
        cuit=body.cuit,
        pasos_habilitados=body.pasos_habilitados,
        email=body.email,
        telefono=body.telefono,
    )
    return OnboardingResponse.from_domain(ob)


@router.get("", response_model=OnboardingListResponse)
async def list_onboardings(
    estado: OnboardingState | None = None,
    paso: Step | None = None,
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
    service: OnboardingService = Depends(get_service),
) -> OnboardingListResponse:
    """Lista onboardings (más recientes primero) para la tabla del dashboard."""
    items, total = await service.list(estado=estado, paso=paso, limit=limit, offset=offset)
    return OnboardingListResponse(items=OnboardingResponse.from_domain_list(items), total=total)


@router.get("/{onboarding_id}", response_model=OnboardingResponse)
async def get_onboarding(
    onboarding_id: UUID,
    service: OnboardingService = Depends(get_service),
) -> OnboardingResponse:
    ob = await service.get(onboarding_id)
    if ob is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="onboarding inexistente")
    return OnboardingResponse.from_domain(ob)


@router.post("/{onboarding_id}/input", response_model=OnboardingResponse)
async def submit_input(
    onboarding_id: UUID,
    body: SubmitInputRequest,
    service: OnboardingService = Depends(get_service),
) -> OnboardingResponse:
    """Entrega el dato de un paso de input; encola el paso siguiente."""
    try:
        ob = await service.submit_input(
            onboarding_id,
            paso=body.paso,
            email=body.email,
            telefono=body.telefono,
            codigo=body.codigo,
        )
    except OnboardingError as exc:
        raise _handle(exc)
    return OnboardingResponse.from_domain(ob)


@router.post("/{onboarding_id}/pause", response_model=OnboardingResponse)
async def pause_onboarding(
    onboarding_id: UUID, service: OnboardingService = Depends(get_service)
) -> OnboardingResponse:
    try:
        return OnboardingResponse.from_domain(await service.pause(onboarding_id))
    except OnboardingError as exc:
        raise _handle(exc)


@router.post("/{onboarding_id}/resume", response_model=OnboardingResponse)
async def resume_onboarding(
    onboarding_id: UUID, service: OnboardingService = Depends(get_service)
) -> OnboardingResponse:
    try:
        return OnboardingResponse.from_domain(await service.resume(onboarding_id))
    except OnboardingError as exc:
        raise _handle(exc)


@router.post("/{onboarding_id}/retry", response_model=OnboardingResponse)
async def retry_onboarding(
    onboarding_id: UUID, service: OnboardingService = Depends(get_service)
) -> OnboardingResponse:
    try:
        return OnboardingResponse.from_domain(await service.retry(onboarding_id))
    except OnboardingError as exc:
        raise _handle(exc)


@router.post("/{onboarding_id}/cancel", response_model=OnboardingResponse)
async def cancel_onboarding(
    onboarding_id: UUID, service: OnboardingService = Depends(get_service)
) -> OnboardingResponse:
    try:
        return OnboardingResponse.from_domain(await service.cancel(onboarding_id))
    except OnboardingError as exc:
        raise _handle(exc)
