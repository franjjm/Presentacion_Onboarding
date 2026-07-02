"""Punto de entrada FastAPI.

El lifespan arma todo el grafo de dependencias una vez: conecta el pool, corre
migraciones, construye el service y arranca el pool de workers. La API queda como
una capa fina por encima.
"""
from __future__ import annotations

import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI

from app.api.metrics_router import router as metrics_router
from app.api.routers import router as onboardings_router
from app.config import settings
from app.logging_config import configure_logging
from app.repositories.alert_rules_repository import AlertRulesRepository
from app.repositories.db import database
from app.repositories.job_queue import JobQueue
from app.repositories.metrics_repository import MetricsRepository
from app.repositories.onboarding_repository import OnboardingRepository
from app.repositories.step_attempt_repository import StepAttemptRepository
from app.services.alert_service import AlertScheduler, AlertService
from app.services.email_sender import build_email_sender
from app.services.metrics_service import MetricsService
from app.services.onboarding_service import OnboardingService
from app.services.risk_scorer import MockRiskScorer
from app.services.worker import WorkerPool

logger = logging.getLogger("onboarding.main")


@asynccontextmanager
async def lifespan(app: FastAPI):
    configure_logging()
    await database.connect()
    await database.run_migrations()
    pool = database.pool
    assert pool is not None

    onboarding_repo = OnboardingRepository()
    job_queue = JobQueue()
    step_attempt_repo = StepAttemptRepository()
    scorer = MockRiskScorer(settings.risk_threshold_low, settings.risk_threshold_high)
    email_sender = build_email_sender(settings.resend_api_key, settings.email_from)

    service = OnboardingService(
        pool,
        onboarding_repo=onboarding_repo,
        job_queue=job_queue,
        step_attempt_repo=step_attempt_repo,
        scorer=scorer,
        email_sender=email_sender,
        settings=settings,
    )
    metrics_service = MetricsService(pool, repo=MetricsRepository())
    app.state.service = service
    app.state.metrics = metrics_service

    workers: WorkerPool | None = None
    alerts: AlertScheduler | None = None
    if settings.run_workers:
        workers = WorkerPool(pool, service=service, job_queue=job_queue, settings=settings)
        workers.start()
        alert_service = AlertService(
            pool,
            metrics=metrics_service,
            rules_repo=AlertRulesRepository(),
            settings=settings,
        )
        alerts = AlertScheduler(alert_service, interval=settings.alert_interval)
        alerts.start()
    app.state.workers = workers

    logger.info("app_started", extra={"run_workers": settings.run_workers})
    try:
        yield
    finally:
        if alerts is not None:
            await alerts.stop()
        if workers is not None:
            await workers.stop()
        await database.disconnect()
        logger.info("app_stopped")


app = FastAPI(title="Onboarding Fintech", version="0.1.0", lifespan=lifespan)
app.include_router(onboardings_router)
app.include_router(metrics_router)


@app.get("/health")
async def health() -> dict:
    return {"status": "ok"}
