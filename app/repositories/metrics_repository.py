"""Repositorio de métricas: lee agregados para el dashboard y las alertas.

Todo se calcula con SQL sobre las mismas tablas operativas (no hay store de
métricas aparte). `step_attempts` es la base del funnel/error-rate/tiempos;
`jobs` da profundidad de cola y dead-letters; `onboardings` da la distribución
de estados.
"""
from __future__ import annotations

import asyncpg

from app.models.enums import STEP_ORDER


class MetricsRepository:
    async def snapshot(self, conn: asyncpg.Connection) -> dict:
        return {
            "estados": await self._estados(conn),
            "funnel": await self._funnel(conn),
            "por_paso": await self._por_paso(conn),
            "cola": await self._cola(conn),
            "riesgo": await self._riesgo(conn),
        }

    async def _estados(self, conn: asyncpg.Connection) -> dict[str, int]:
        rows = await conn.fetch("SELECT estado, count(*) AS n FROM onboardings GROUP BY estado")
        return {r["estado"]: r["n"] for r in rows}

    async def _funnel(self, conn: asyncpg.Connection) -> list[dict]:
        """Cuántos onboardings completaron con éxito cada paso (orden canónico)."""
        rows = await conn.fetch(
            """
            SELECT paso, count(DISTINCT onboarding_id) AS n
            FROM step_attempts
            WHERE estado = 'success'
            GROUP BY paso
            """
        )
        ok = {r["paso"]: r["n"] for r in rows}
        return [{"paso": s.value, "completados": ok.get(s.value, 0)} for s in STEP_ORDER]

    async def _por_paso(self, conn: asyncpg.Connection) -> list[dict]:
        """Error rate y tiempo promedio por paso (sobre intentos finalizados)."""
        rows = await conn.fetch(
            """
            SELECT
                paso,
                count(*) FILTER (WHERE estado IN ('success','failed'))            AS intentos,
                count(*) FILTER (WHERE estado = 'failed')                          AS fallidos,
                avg(EXTRACT(EPOCH FROM (finalizado - iniciado)))
                    FILTER (WHERE estado = 'success' AND finalizado IS NOT NULL)   AS avg_seg
            FROM step_attempts
            GROUP BY paso
            """
        )
        by_paso = {r["paso"]: r for r in rows}
        out: list[dict] = []
        for s in STEP_ORDER:
            r = by_paso.get(s.value)
            intentos = r["intentos"] if r else 0
            fallidos = r["fallidos"] if r else 0
            avg_seg = float(r["avg_seg"]) if r and r["avg_seg"] is not None else None
            out.append(
                {
                    "paso": s.value,
                    "intentos": intentos,
                    "fallidos": fallidos,
                    "error_rate": (fallidos / intentos) if intentos else 0.0,
                    "avg_seg": avg_seg,
                }
            )
        return out

    async def _cola(self, conn: asyncpg.Connection) -> dict[str, int]:
        rows = await conn.fetch("SELECT estado, count(*) AS n FROM jobs GROUP BY estado")
        counts = {r["estado"]: r["n"] for r in rows}
        return {
            "pending": counts.get("pending", 0),
            "running": counts.get("running", 0),
            "dead": counts.get("dead", 0),
        }

    async def _riesgo(self, conn: asyncpg.Connection) -> dict[str, int]:
        rows = await conn.fetch(
            "SELECT risk_categoria, count(*) AS n FROM onboardings WHERE risk_categoria IS NOT NULL GROUP BY risk_categoria"
        )
        return {r["risk_categoria"]: r["n"] for r in rows}
