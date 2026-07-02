"""OnboardingService: orquesta el ciclo de vida de un onboarding.

Es el cerebro del motor. Responsabilidades:
  * iniciar un onboarding (crear registro + encolar el primer job, responder ya).
  * procesar un job = avanzar un paso, con timeout, retry+backoff, dead-letter e
    idempotencia (todo el efecto de un paso + el cierre del job + el encolado del
    siguiente ocurren en UNA transacción → atomicidad).
  * recibir input del usuario y encolar el paso siguiente.
  * pausar / reanudar / reintentar / cancelar / consultar.

No toca la DB directamente: usa repos. No expone HTTP: eso es la capa api.
"""
from __future__ import annotations

import asyncio
import logging
from datetime import datetime, timedelta, timezone
from uuid import UUID

import asyncpg

from app.config import Settings
from app.models.enums import (
    STEP_TYPE,
    JobStatus,
    OnboardingState,
    Step,
    StepAttemptStatus,
    StepType,
)
from app.models.job import Job
from app.models.onboarding import Onboarding
from app.repositories.job_queue import JobQueue
from app.repositories.onboarding_repository import OnboardingRepository
from app.repositories.step_attempt_repository import StepAttemptRepository
from app.services.email_sender import EmailSender
from app.services.risk_scorer import RiskScorer
from app.services.steps import STEP_HANDLERS, StepContext, StepResult

logger = logging.getLogger("onboarding.service")


def _now() -> datetime:
    return datetime.now(timezone.utc)


class OnboardingError(Exception):
    """Error de regla de negocio (lo traduce la API a 4xx)."""


class OnboardingService:
    def __init__(
        self,
        pool: asyncpg.Pool,
        *,
        onboarding_repo: OnboardingRepository,
        job_queue: JobQueue,
        step_attempt_repo: StepAttemptRepository,
        scorer: RiskScorer,
        email_sender: EmailSender,
        settings: Settings,
    ) -> None:
        self._pool = pool
        self._onboardings = onboarding_repo
        self._jobs = job_queue
        self._attempts = step_attempt_repo
        self._scorer = scorer
        self._email_sender = email_sender
        self._settings = settings

    # -- Iniciar ------------------------------------------------------------

    async def start(
        self,
        *,
        cuit: str,
        pasos_habilitados: list[Step] | None,
        email: str | None = None,
        telefono: str | None = None,
    ) -> Onboarding:
        """Crea el onboarding, encola el primer job y responde al instante.

        La API NO ejecuta pasos: sólo deja el primer job en la cola.
        """
        enabled = Onboarding.normalize_enabled(pasos_habilitados)
        first = enabled[0]
        async with self._pool.acquire() as conn:
            async with conn.transaction():
                onboarding = await self._onboardings.create(
                    conn,
                    cuit=cuit,
                    pasos_habilitados=enabled,
                    email=email,
                    telefono=telefono,
                    paso_actual=first,
                )
                await self._onboardings.set_estado(
                    conn, onboarding.id, OnboardingState.RUNNING, paso_actual=first
                )
                await self._jobs.enqueue(
                    conn,
                    onboarding_id=onboarding.id,
                    paso=first,
                    max_intentos=self._settings.max_intentos,
                )
        logger.info(
            "onboarding_started",
            extra={"correlation_id": str(onboarding.id), "paso": first.value, "cuit": cuit},
        )
        onboarding.estado = OnboardingState.RUNNING
        return onboarding

    # -- Procesar un job (lo llama el worker) -------------------------------

    async def process_job(self, job: Job) -> None:
        """Ejecuta el paso de un job ya tomado (claimed) por un worker.

        `job.intentos` ya viene incrementado por el claim. Acá decidimos:
        éxito → cerrar job + avanzar; fallo/timeout → retry con backoff o dead.
        """
        log_ctx = {
            "correlation_id": str(job.onboarding_id),
            "paso": job.paso.value,
            "intento": job.intentos,
            "job_id": str(job.id),
        }
        attempt_id = await self._record_attempt_start(job)

        try:
            await self._execute_and_advance(job, log_ctx)
        except Exception as exc:  # incluye TimeoutError
            await self._handle_failure(job, attempt_id, exc, log_ctx)
            return

        # Éxito (CONTINUE o WAIT_INPUT): cerramos la traza del intento.
        await self._finish_attempt(attempt_id, StepAttemptStatus.SUCCESS)

    async def _execute_and_advance(self, job: Job, log_ctx: dict) -> None:
        #
        timeout = self._settings.step_timeout
        async with self._pool.acquire() as conn:
            async with conn.transaction():
                onboarding = await self._onboardings.get(conn, job.onboarding_id)
                if onboarding is None:
                    raise OnboardingError("onboarding inexistente")

                handler = STEP_HANDLERS[job.paso]
                ctx = StepContext(
                    onboarding=onboarding,
                    conn=conn,
                    onboarding_repo=self._onboardings,
                    scorer=self._scorer,
                    email_sender=self._email_sender,
                    log_ctx=log_ctx,
                )
                # Timeout por intento (requisito): si el paso cuelga, aborta y reintenta.
                result = await asyncio.wait_for(handler(ctx), timeout=timeout)

                if result is StepResult.WAIT_INPUT:
                    # El lado automático corrió; soltamos el job y esperamos el dato.
                    await self._jobs.complete(conn, job.id)
                    await self._onboardings.set_estado(
                        conn, onboarding.id, OnboardingState.ESPERANDO_INPUT, paso_actual=job.paso
                    )
                    logger.info("step_waiting_input", extra=log_ctx)
                    return

                # CONTINUE: cerramos el job y encolamos el siguiente (o completamos).
                await self._jobs.complete(conn, job.id)
                nxt = onboarding.next_step(job.paso)
                if nxt is None:
                    await self._onboardings.set_estado(
                        conn, onboarding.id, OnboardingState.COMPLETED, paso_actual=job.paso
                    )
                    logger.info("onboarding_completed", extra=log_ctx)
                else:
                    await self._enqueue_or_wait_next(conn, onboarding, nxt, log_ctx)

    async def _enqueue_or_wait_next(
        self, conn: asyncpg.Connection, onboarding: Onboarding, nxt: Step, log_ctx: dict
    ) -> None:
        """Encola el próximo paso. (El tipo del próximo paso lo resuelve su handler
        cuando un worker lo tome; acá sólo lo dejamos en la cola en estado running.)"""
        await self._jobs.enqueue(
            conn,
            onboarding_id=onboarding.id,
            paso=nxt,
            max_intentos=self._settings.max_intentos,
        )
        await self._onboardings.set_estado(
            conn, onboarding.id, OnboardingState.RUNNING, paso_actual=nxt
        )
        logger.info("step_advanced", extra={**log_ctx, "next_paso": nxt.value})

    async def _handle_failure(self, job: Job, attempt_id: UUID, exc: Exception, log_ctx: dict) -> None:
        error = f"{type(exc).__name__}: {exc}"
        is_timeout = isinstance(exc, asyncio.TimeoutError)
        async with self._pool.acquire() as conn:
            async with conn.transaction():
                if job.intentos >= job.max_intentos:
                    await self._jobs.mark_dead(conn, job.id, error)
                    await self._onboardings.set_estado(
                        conn, job.onboarding_id, OnboardingState.FAILED, paso_actual=job.paso
                    )
                    logger.error("step_dead_letter", extra={**log_ctx, "error": error})
                else:
                    delay = job.next_backoff_seconds(
                        self._settings.backoff_base, self._settings.backoff_factor
                    )
                    run_at = _now() + timedelta(seconds=delay)
                    await self._jobs.fail_retry(conn, job.id, error=error, run_at=run_at)
                    logger.warning(
                        "step_retry_scheduled",
                        extra={**log_ctx, "error": error, "retry_in_s": delay, "timeout": is_timeout},
                    )
        await self._finish_attempt(attempt_id, StepAttemptStatus.FAILED, error=error)

    # -- Input del usuario --------------------------------------------------

    async def submit_input(
        self,
        onboarding_id: UUID,
        *,
        paso: Step,
        email: str | None = None,
        telefono: str | None = None,
        codigo: str | None = None,
    ) -> Onboarding:
        """Recibe el dato de un paso de input y encola el paso siguiente.

        Valida que el onboarding esté `esperando_input` en exactamente ese paso.
        Para email_confirmation, además valida el código emitido por el paso.
        """
        async with self._pool.acquire() as conn:
            async with conn.transaction():
                onboarding = await self._onboardings.get(conn, onboarding_id)
                if onboarding is None:
                    raise OnboardingError("onboarding inexistente")
                if onboarding.estado is not OnboardingState.ESPERANDO_INPUT:
                    raise OnboardingError(
                        f"el onboarding no está esperando input (estado={onboarding.estado.value})"
                    )
                if onboarding.paso_actual is not paso:
                    raise OnboardingError(
                        f"se esperaba input para {onboarding.paso_actual.value if onboarding.paso_actual else None}, "
                        f"no para {paso.value}"
                    )
                if STEP_TYPE[paso] is not StepType.INPUT:
                    raise OnboardingError(f"{paso.value} no es un paso de input")

                if paso is Step.EMAIL_CONFIRMATION:
                    if onboarding.email_code is None or (codigo or "").strip() != onboarding.email_code:
                        raise OnboardingError("código de verificación inválido")

                await self._onboardings.set_input(conn, onboarding_id, email=email, telefono=telefono)

                nxt = onboarding.next_step(paso)
                if nxt is None:
                    await self._onboardings.set_estado(
                        conn, onboarding_id, OnboardingState.COMPLETED, paso_actual=paso
                    )
                else:
                    await self._jobs.enqueue(
                        conn,
                        onboarding_id=onboarding_id,
                        paso=nxt,
                        max_intentos=self._settings.max_intentos,
                    )
                    await self._onboardings.set_estado(
                        conn, onboarding_id, OnboardingState.RUNNING, paso_actual=nxt
                    )
                fresh = await self._onboardings.get(conn, onboarding_id)
        logger.info(
            "input_received",
            extra={"correlation_id": str(onboarding_id), "paso": paso.value, "next_paso": nxt.value if nxt else None},
        )
        assert fresh is not None
        return fresh

    # -- Acciones de control ------------------------------------------------

    async def pause(self, onboarding_id: UUID) -> Onboarding:
        async with self._pool.acquire() as conn:
            async with conn.transaction():
                ob = await self._require(conn, onboarding_id)
                if ob.estado in (OnboardingState.COMPLETED, OnboardingState.FAILED, OnboardingState.CANCELLED):
                    raise OnboardingError(f"no se puede pausar un onboarding {ob.estado.value}")
                # Sacamos de la cola el job pendiente (si lo hay). Uno running
                # terminará su intento; el reaper/retry no lo re-encola por estado.
                await conn.execute(
                    "DELETE FROM jobs WHERE onboarding_id = $1 AND estado = 'pending'", onboarding_id
                )
                await self._onboardings.set_estado(conn, onboarding_id, OnboardingState.PAUSED)
                fresh = await self._require(conn, onboarding_id)
        logger.info("onboarding_paused", extra={"correlation_id": str(onboarding_id)})
        return fresh

    async def resume(self, onboarding_id: UUID) -> Onboarding:
        async with self._pool.acquire() as conn:
            async with conn.transaction():
                ob = await self._require(conn, onboarding_id)
                if ob.estado is not OnboardingState.PAUSED:
                    raise OnboardingError(f"sólo se reanuda un onboarding pausado (estado={ob.estado.value})")
                paso = ob.paso_actual or ob.first_step()
                if STEP_TYPE[paso] is StepType.INPUT:
                    await self._onboardings.set_estado(
                        conn, onboarding_id, OnboardingState.ESPERANDO_INPUT, paso_actual=paso
                    )
                else:
                    await self._jobs.enqueue(
                        conn, onboarding_id=onboarding_id, paso=paso, max_intentos=self._settings.max_intentos
                    )
                    await self._onboardings.set_estado(
                        conn, onboarding_id, OnboardingState.RUNNING, paso_actual=paso
                    )
                fresh = await self._require(conn, onboarding_id)
        logger.info("onboarding_resumed", extra={"correlation_id": str(onboarding_id)})
        return fresh

    async def retry(self, onboarding_id: UUID) -> Onboarding:
        """Reintenta un onboarding `failed`: re-encola su paso actual con intentos a cero."""
        async with self._pool.acquire() as conn:
            async with conn.transaction():
                ob = await self._require(conn, onboarding_id)
                if ob.estado is not OnboardingState.FAILED:
                    raise OnboardingError(f"sólo se reintenta un onboarding failed (estado={ob.estado.value})")
                paso = ob.paso_actual or ob.first_step()
                # Limpiamos el dead job de ese paso para respetar el índice único parcial.
                await conn.execute(
                    "DELETE FROM jobs WHERE onboarding_id = $1 AND paso = $2 AND estado = 'dead'",
                    onboarding_id, paso.value,
                )
                await self._jobs.enqueue(
                    conn, onboarding_id=onboarding_id, paso=paso, max_intentos=self._settings.max_intentos
                )
                await self._onboardings.set_estado(
                    conn, onboarding_id, OnboardingState.RUNNING, paso_actual=paso
                )
                fresh = await self._require(conn, onboarding_id)
        logger.info("onboarding_retried", extra={"correlation_id": str(onboarding_id), "paso": paso.value})
        return fresh

    async def cancel(self, onboarding_id: UUID) -> Onboarding:
        async with self._pool.acquire() as conn:
            async with conn.transaction():
                ob = await self._require(conn, onboarding_id)
                if ob.estado in (OnboardingState.COMPLETED, OnboardingState.CANCELLED):
                    raise OnboardingError(f"no se puede cancelar un onboarding {ob.estado.value}")
                await conn.execute(
                    "DELETE FROM jobs WHERE onboarding_id = $1 AND estado IN ('pending','failed')",
                    onboarding_id,
                )
                await self._onboardings.set_estado(conn, onboarding_id, OnboardingState.CANCELLED)
                fresh = await self._require(conn, onboarding_id)
        logger.info("onboarding_cancelled", extra={"correlation_id": str(onboarding_id)})
        return fresh

    # -- Lectura ------------------------------------------------------------

    async def get(self, onboarding_id: UUID) -> Onboarding | None:
        async with self._pool.acquire() as conn:
            return await self._onboardings.get(conn, onboarding_id)

    async def list(
        self,
        *,
        estado: OnboardingState | None = None,
        paso: Step | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> tuple[list[Onboarding], int]:
        """Devuelve (items, total) para la tabla del dashboard."""
        async with self._pool.acquire() as conn:
            items = await self._onboardings.list(
                conn, estado=estado, paso=paso, limit=limit, offset=offset
            )
            total = await self._onboardings.count(conn, estado=estado, paso=paso)
        return items, total

    # -- Helpers ------------------------------------------------------------

    async def _require(self, conn: asyncpg.Connection, onboarding_id: UUID) -> Onboarding:
        ob = await self._onboardings.get(conn, onboarding_id)
        if ob is None:
            raise OnboardingError("onboarding inexistente")
        return ob

    async def _record_attempt_start(self, job: Job) -> UUID:
        async with self._pool.acquire() as conn:
            return await self._attempts.start(
                conn, onboarding_id=job.onboarding_id, paso=job.paso, intento=job.intentos
            )

    async def _finish_attempt(
        self, attempt_id: UUID, estado: StepAttemptStatus, *, error: str | None = None
    ) -> None:
        async with self._pool.acquire() as conn:
            await self._attempts.finish(conn, attempt_id, estado=estado, error=error)
