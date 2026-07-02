"""Fixtures de test: pool a un Postgres real + service armado.

Los tests del motor son de integración (necesitan SKIP LOCKED, índices parciales,
transacciones reales): no se mockea la DB. Si no hay Postgres disponible, la
suite se saltea entera en vez de fallar.

DB de test: TEST_DATABASE_URL (default postgres local del compose).
"""
from __future__ import annotations

import os

import asyncpg
import pytest
import pytest_asyncio

from app.config import settings
from app.repositories.db import Database
from app.repositories.job_queue import JobQueue
from app.repositories.onboarding_repository import OnboardingRepository
from app.repositories.step_attempt_repository import StepAttemptRepository
from app.services.email_sender import MockEmailSender
from app.services.onboarding_service import OnboardingService
from app.services.risk_scorer import MockRiskScorer

TEST_DSN = os.environ.get(
    "TEST_DATABASE_URL", "postgresql://onboarding:onboarding@localhost:5432/onboarding"
)


@pytest_asyncio.fixture
async def pool() -> asyncpg.Pool:
    db = Database(TEST_DSN)
    try:
        await db.connect()
    except Exception as exc:  # noqa: BLE001
        pytest.skip(f"Postgres no disponible para tests de integración: {exc}")
    await db.run_migrations()
    assert db.pool is not None
    async with db.pool.acquire() as conn:
        await conn.execute(
            "TRUNCATE jobs, step_attempts, onboardings RESTART IDENTITY CASCADE"
        )
    yield db.pool
    await db.disconnect()


@pytest.fixture
def service(pool: asyncpg.Pool) -> OnboardingService:
    return OnboardingService(
        pool,
        onboarding_repo=OnboardingRepository(),
        job_queue=JobQueue(),
        step_attempt_repo=StepAttemptRepository(),
        scorer=MockRiskScorer(settings.risk_threshold_low, settings.risk_threshold_high),
        email_sender=MockEmailSender(),
        settings=settings,
    )
