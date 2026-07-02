"""Tests de integración del motor: los requisitos gating.

Cubren: happy path, paso de input (esperando_input), retry+backoff, reanudación
tras caída (reaper) e idempotencia. Se ejecutan contra un Postgres real.
"""
from __future__ import annotations

import asyncpg
import pytest

from app.config import Settings
from app.models.enums import OnboardingState, Step, StepAttemptStatus
from app.repositories.job_queue import JobQueue
from app.repositories.onboarding_repository import OnboardingRepository
from app.repositories.step_attempt_repository import StepAttemptRepository
from app.services.email_sender import MockEmailSender
from app.services.onboarding_service import OnboardingError, OnboardingService
from app.services.risk_scorer import MockRiskScorer
from app.services import steps as steps_mod

pytestmark = pytest.mark.asyncio


# --- helpers -----------------------------------------------------------------

def _build_service(pool: asyncpg.Pool, settings: Settings) -> OnboardingService:
    return OnboardingService(
        pool,
        onboarding_repo=OnboardingRepository(),
        job_queue=JobQueue(),
        step_attempt_repo=StepAttemptRepository(),
        scorer=MockRiskScorer(settings.risk_threshold_low, settings.risk_threshold_high),
        email_sender=MockEmailSender(),
        settings=settings,
    )


async def _drain(service: OnboardingService, pool: asyncpg.Pool, max_iters: int = 200) -> None:
    """Procesa secuencialmente todos los jobs elegibles (claim + process)."""
    queue = JobQueue()
    for _ in range(max_iters):
        async with pool.acquire() as conn:
            job = await queue.claim(conn, worker_id="test", lock_timeout=60)
        if job is None:
            return
        await service.process_job(job)


async def _attempts(pool: asyncpg.Pool, onboarding_id, paso: Step) -> list[str]:
    async with pool.acquire() as conn:
        rows = await conn.fetch(
            "SELECT estado FROM step_attempts WHERE onboarding_id = $1 AND paso = $2 ORDER BY iniciado",
            onboarding_id, paso.value,
        )
    return [r["estado"] for r in rows]


# --- tests -------------------------------------------------------------------

async def test_happy_path_completes(service: OnboardingService, pool: asyncpg.Pool):
    ob = await service.start(cuit="20111111111", pasos_habilitados=[])
    await _drain(service, pool)

    fresh = await service.get(ob.id)
    assert fresh is not None
    assert fresh.estado is OnboardingState.COMPLETED
    assert fresh.risk_score is not None          # paso 6 corrió
    assert fresh.risk_categoria is not None
    assert fresh.cbu is not None                 # paso 7 creó cuenta


async def test_input_step_waits_then_resumes(service: OnboardingService, pool: asyncpg.Pool):
    ob = await service.start(
        cuit="20222222222", pasos_habilitados=[Step.EMAIL_CONFIRMATION], email="a@b.com"
    )
    await _drain(service, pool)

    fresh = await service.get(ob.id)
    assert fresh.estado is OnboardingState.ESPERANDO_INPUT
    assert fresh.paso_actual is Step.EMAIL_CONFIRMATION
    assert fresh.email_code is not None  # el paso emitió un código de verificación

    # No debe haber ningún job vivo mientras espera input.
    async with pool.acquire() as conn:
        live = await conn.fetchval(
            "SELECT count(*) FROM jobs WHERE onboarding_id = $1 AND estado IN ('pending','running')",
            ob.id,
        )
    assert live == 0

    # Un código equivocado se rechaza y el onboarding sigue esperando input.
    with pytest.raises(OnboardingError):
        await service.submit_input(ob.id, paso=Step.EMAIL_CONFIRMATION, codigo="000000-mal")
    assert (await service.get(ob.id)).estado is OnboardingState.ESPERANDO_INPUT

    # Con el código correcto avanza y completa.
    await service.submit_input(ob.id, paso=Step.EMAIL_CONFIRMATION, codigo=fresh.email_code)
    await _drain(service, pool)

    fresh = await service.get(ob.id)
    assert fresh.estado is OnboardingState.COMPLETED


async def test_retry_with_backoff_then_success(pool: asyncpg.Pool, monkeypatch):
    # backoff_base=0 para que el retry sea elegible de inmediato en el test.
    settings = Settings(backoff_base=0.0, backoff_factor=1.0, max_intentos=5, step_timeout=5.0)
    service = _build_service(pool, settings)

    original = steps_mod.STEP_HANDLERS[Step.RISK_SCORING]
    calls = {"n": 0}

    async def flaky(ctx):
        calls["n"] += 1
        if calls["n"] < 3:
            raise RuntimeError("fallo transitorio")
        return await original(ctx)

    monkeypatch.setitem(steps_mod.STEP_HANDLERS, Step.RISK_SCORING, flaky)

    ob = await service.start(cuit="20333333333", pasos_habilitados=[])
    await _drain(service, pool)

    fresh = await service.get(ob.id)
    assert fresh.estado is OnboardingState.COMPLETED
    # 2 intentos fallidos + 1 exitoso quedaron como traza.
    estados = await _attempts(pool, ob.id, Step.RISK_SCORING)
    assert estados.count(StepAttemptStatus.FAILED.value) == 2
    assert estados.count(StepAttemptStatus.SUCCESS.value) == 1


async def test_dead_letter_after_exhausting_retries(pool: asyncpg.Pool, monkeypatch):
    settings = Settings(backoff_base=0.0, backoff_factor=1.0, max_intentos=2, step_timeout=5.0)
    service = _build_service(pool, settings)

    async def always_fails(ctx):
        raise RuntimeError("siempre falla")

    monkeypatch.setitem(steps_mod.STEP_HANDLERS, Step.RISK_SCORING, always_fails)

    ob = await service.start(cuit="20444444444", pasos_habilitados=[])
    await _drain(service, pool)

    fresh = await service.get(ob.id)
    assert fresh.estado is OnboardingState.FAILED
    async with pool.acquire() as conn:
        dead = await conn.fetchval(
            "SELECT count(*) FROM jobs WHERE onboarding_id = $1 AND estado = 'dead'", ob.id
        )
    assert dead == 1


async def test_resume_after_crash_via_reaper(service: OnboardingService, pool: asyncpg.Pool):
    ob = await service.start(cuit="20555555555", pasos_habilitados=[])
    queue = JobQueue()

    # Simula un worker que toma el job y muere: el lock vence de inmediato.
    async with pool.acquire() as conn:
        job = await queue.claim(conn, worker_id="dead-worker", lock_timeout=-1)
    assert job is not None

    # Antes del reaper, el job está running y no se puede reclamar.
    async with pool.acquire() as conn:
        again = await queue.claim(conn, worker_id="other", lock_timeout=60)
    assert again is None

    # El reaper recupera el job colgado.
    async with pool.acquire() as conn:
        recovered = await queue.reap_stale(conn)
    assert recovered == 1

    # Y el onboarding se reanuda hasta completarse.
    await _drain(service, pool)
    fresh = await service.get(ob.id)
    assert fresh.estado is OnboardingState.COMPLETED


async def test_idempotent_account_creation(service: OnboardingService, pool: asyncpg.Pool):
    ob = await service.start(cuit="20666666666", pasos_habilitados=[])
    await _drain(service, pool)
    fresh = await service.get(ob.id)
    assert fresh.estado is OnboardingState.COMPLETED
    cbu_original = fresh.cbu

    # Re-encolamos account_creation a mano (como si se reprocesara el paso).
    async with pool.acquire() as conn:
        await conn.execute(
            "INSERT INTO jobs (onboarding_id, paso, estado, max_intentos) VALUES ($1, $2, 'pending', 3)",
            ob.id, Step.ACCOUNT_CREATION.value,
        )
    await _drain(service, pool)

    fresh = await service.get(ob.id)
    # No se creó una segunda cuenta: el CBU es el mismo.
    assert fresh.cbu == cbu_original


async def test_risk_score_is_deterministic(service: OnboardingService, pool: asyncpg.Pool):
    a = await service.start(cuit="20777777777", pasos_habilitados=[])
    b = await service.start(cuit="20777777777", pasos_habilitados=[])
    await _drain(service, pool)
    fa, fb = await service.get(a.id), await service.get(b.id)
    assert fa.risk_score == fb.risk_score  # mismo CUIT => mismo score
