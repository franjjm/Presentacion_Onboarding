"""Repositorio de onboardings: lectura/escritura del estado.

Los métodos reciben una conexión (`asyncpg.Connection`) para que el service
pueda componer varias escrituras en una sola transacción (atomicidad e
idempotencia del avance de paso).
"""
from __future__ import annotations

import json
from uuid import UUID

import asyncpg

from app.models.enums import OnboardingState, RiskCategoria, Step
from app.models.onboarding import Onboarding


def _row_to_onboarding(row: asyncpg.Record) -> Onboarding:
    pasos = json.loads(row["pasos_habilitados"]) if isinstance(row["pasos_habilitados"], str) else row["pasos_habilitados"]
    meta = json.loads(row["metadata"]) if isinstance(row["metadata"], str) else row["metadata"]
    return Onboarding(
        id=row["id"],
        cuit=row["cuit"],
        estado=OnboardingState(row["estado"]),
        paso_actual=Step(row["paso_actual"]) if row["paso_actual"] else None,
        pasos_habilitados=[Step(s) for s in pasos],
        risk_score=row["risk_score"],
        risk_categoria=RiskCategoria(row["risk_categoria"]) if row["risk_categoria"] else None,
        cbu=row["cbu"],
        email=row["email"],
        telefono=row["telefono"],
        email_code=row["email_code"],
        created_at=row["created_at"],
        updated_at=row["updated_at"],
        metadata=meta or {},
    )


class OnboardingRepository:
    async def create(
        self,
        conn: asyncpg.Connection,
        *,
        cuit: str,
        pasos_habilitados: list[Step],
        email: str | None,
        telefono: str | None,
        paso_actual: Step,
    ) -> Onboarding:
        row = await conn.fetchrow(
            """
            INSERT INTO onboardings (cuit, estado, paso_actual, pasos_habilitados, email, telefono)
            VALUES ($1, $2, $3, $4::jsonb, $5, $6)
            RETURNING *
            """,
            cuit,
            OnboardingState.PENDING.value,
            paso_actual.value,
            json.dumps([s.value for s in pasos_habilitados]),
            email,
            telefono,
        )
        return _row_to_onboarding(row)

    async def get(self, conn: asyncpg.Connection, onboarding_id: UUID) -> Onboarding | None:
        row = await conn.fetchrow("SELECT * FROM onboardings WHERE id = $1", onboarding_id)
        return _row_to_onboarding(row) if row else None

    def _filters(self, estado: OnboardingState | None, paso: Step | None) -> tuple[str, list]:
        clauses: list[str] = []
        args: list = []
        if estado is not None:
            args.append(estado.value)
            clauses.append(f"estado = ${len(args)}")
        if paso is not None:
            args.append(paso.value)
            clauses.append(f"paso_actual = ${len(args)}")
        where = ("WHERE " + " AND ".join(clauses)) if clauses else ""
        return where, args

    async def list(
        self,
        conn: asyncpg.Connection,
        *,
        estado: OnboardingState | None = None,
        paso: Step | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> list[Onboarding]:
        where, args = self._filters(estado, paso)
        args.append(limit)
        limit_idx = len(args)
        args.append(offset)
        offset_idx = len(args)
        rows = await conn.fetch(
            f"SELECT * FROM onboardings {where} ORDER BY created_at DESC LIMIT ${limit_idx} OFFSET ${offset_idx}",
            *args,
        )
        return [_row_to_onboarding(r) for r in rows]

    async def count(
        self,
        conn: asyncpg.Connection,
        *,
        estado: OnboardingState | None = None,
        paso: Step | None = None,
    ) -> int:
        where, args = self._filters(estado, paso)
        return await conn.fetchval(f"SELECT count(*) FROM onboardings {where}", *args)

    async def set_estado(
        self,
        conn: asyncpg.Connection,
        onboarding_id: UUID,
        estado: OnboardingState,
        *,
        paso_actual: Step | None = None,
    ) -> None:
        await conn.execute(
            """
            UPDATE onboardings
            SET estado = $2,
                paso_actual = COALESCE($3, paso_actual),
                updated_at = now()
            WHERE id = $1
            """,
            onboarding_id,
            estado.value,
            paso_actual.value if paso_actual else None,
        )

    async def set_risk(
        self,
        conn: asyncpg.Connection,
        onboarding_id: UUID,
        score: int,
        categoria: RiskCategoria,
    ) -> None:
        await conn.execute(
            "UPDATE onboardings SET risk_score = $2, risk_categoria = $3, updated_at = now() WHERE id = $1",
            onboarding_id,
            score,
            categoria.value,
        )

    async def set_cbu(self, conn: asyncpg.Connection, onboarding_id: UUID, cbu: str) -> None:
        await conn.execute(
            "UPDATE onboardings SET cbu = $2, updated_at = now() WHERE id = $1",
            onboarding_id,
            cbu,
        )

    async def set_email_code(self, conn: asyncpg.Connection, onboarding_id: UUID, code: str) -> None:
        await conn.execute(
            "UPDATE onboardings SET email_code = $2, updated_at = now() WHERE id = $1",
            onboarding_id,
            code,
        )

    async def set_input(
        self,
        conn: asyncpg.Connection,
        onboarding_id: UUID,
        *,
        email: str | None = None,
        telefono: str | None = None,
    ) -> None:
        await conn.execute(
            """
            UPDATE onboardings
            SET email = COALESCE($2, email),
                telefono = COALESCE($3, telefono),
                updated_at = now()
            WHERE id = $1
            """,
            onboarding_id,
            email,
            telefono,
        )
