"""Repositorio de reglas de alerta.

Lee reglas habilitadas y registra cuándo se disparó cada una (para el cooldown
anti-spam).
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from uuid import UUID

import asyncpg


@dataclass
class AlertRule:
    id: UUID
    tipo: str
    umbral: float
    canal_slack: str | None
    cooldown_seg: int
    last_fired_at: datetime | None
    enabled: bool

    def en_cooldown(self, now: datetime) -> bool:
        if self.last_fired_at is None:
            return False
        return (now - self.last_fired_at).total_seconds() < self.cooldown_seg


class AlertRulesRepository:
    async def enabled_rules(self, conn: asyncpg.Connection) -> list[AlertRule]:
        rows = await conn.fetch("SELECT * FROM alert_rules WHERE enabled = TRUE")
        return [
            AlertRule(
                id=r["id"],
                tipo=r["tipo"],
                umbral=r["umbral"],
                canal_slack=r["canal_slack"],
                cooldown_seg=r["cooldown_seg"],
                last_fired_at=r["last_fired_at"],
                enabled=r["enabled"],
            )
            for r in rows
        ]

    async def mark_fired(self, conn: asyncpg.Connection, rule_id: UUID, fired_at: datetime) -> None:
        await conn.execute(
            "UPDATE alert_rules SET last_fired_at = $2 WHERE id = $1", rule_id, fired_at
        )
