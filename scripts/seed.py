"""Seed de carga: lanza N onboardings de golpe contra la API.

Reproducible (RNG con semilla fija) y fuerza un **mix** de categorías de riesgo
para que el funnel y las alertas tengan algo que mostrar. Como el score es
determinístico por CUIT (sha256(cuit) % 101), elegimos CUITs por bucket de
categoría adrede.

Uso:
    SEED_API_URL=http://localhost:8000 SEED_COUNT=200 python -m scripts.seed
"""
from __future__ import annotations

import asyncio
import hashlib
import os
import random

import httpx

API_URL = os.environ.get("SEED_API_URL", "http://localhost:8000")
COUNT = int(os.environ.get("SEED_COUNT", "200"))
CONCURRENCY = int(os.environ.get("SEED_CONCURRENCY", "50"))
THRESHOLD_LOW = int(os.environ.get("APP_RISK_THRESHOLD_LOW", "33"))
THRESHOLD_HIGH = int(os.environ.get("APP_RISK_THRESHOLD_HIGH", "66"))

# Reparto objetivo del mix de categorías de riesgo.
MIX = {"low": 0.34, "medium": 0.33, "high": 0.33}


def _score(cuit: str) -> int:
    return int(hashlib.sha256(cuit.encode()).hexdigest(), 16) % 101


def _categoria(score: int) -> str:
    # Score alto = riesgo bajo; score bajo = riesgo alto.
    if score <= THRESHOLD_LOW:
        return "high"
    if score >= THRESHOLD_HIGH:
        return "low"
    return "medium"


def _cuit_for_category(target: str, rng: random.Random) -> str:
    """Busca (determinísticamente) un CUIT cuyo score caiga en la categoría pedida."""
    while True:
        cuit = f"20{rng.randint(100000000, 999999999)}"
        if _categoria(_score(cuit)) == target:
            return cuit


def _build_plan(rng: random.Random) -> list[dict]:
    """Arma la lista de payloads de onboarding con el mix deseado."""
    plan: list[dict] = []
    for cat, frac in MIX.items():
        for _ in range(round(COUNT * frac)):
            cuit = _cuit_for_category(cat, rng)
            # ~25% incluye un paso de input (quedarán en esperando_input).
            # Usamos phone_verification (mock, sin efectos externos) para no
            # disparar cientos de emails reales si hay una API key de Resend.
            if rng.random() < 0.25:
                payload = {
                    "cuit": cuit,
                    "pasos_habilitados": ["phone_verification"],
                    "telefono": "1122334455",
                }
            else:
                payload = {"cuit": cuit, "pasos_habilitados": []}
            plan.append(payload)
    rng.shuffle(plan)
    return plan


async def _post(client: httpx.AsyncClient, sem: asyncio.Semaphore, payload: dict) -> bool:
    async with sem:
        try:
            r = await client.post(f"{API_URL}/onboardings", json=payload, timeout=30)
            return r.status_code == 201
        except Exception as exc:  # noqa: BLE001
            print(f"error POST onboarding: {exc}")
            return False


async def main() -> None:
    rng = random.Random(42)  # semilla fija => reproducible
    plan = _build_plan(rng)
    print(f"seeding {len(plan)} onboardings contra {API_URL} (concurrency={CONCURRENCY})")
    sem = asyncio.Semaphore(CONCURRENCY)
    async with httpx.AsyncClient() as client:
        results = await asyncio.gather(*(_post(client, sem, p) for p in plan))
    ok = sum(results)
    print(f"listo: {ok}/{len(plan)} creados")


if __name__ == "__main__":
    asyncio.run(main())
