"""Endpoints de métricas: pull (REST) y push (SSE).

El dashboard consume `/metrics/stream` (Server-Sent Events) para refrescarse en
tiempo real sin pollear. `/metrics` queda para consultas puntuales.
"""
from __future__ import annotations

import asyncio
import json

from fastapi import APIRouter, Request
from fastapi.responses import StreamingResponse

from app.services.metrics_service import MetricsService

router = APIRouter(tags=["metrics"])

SSE_INTERVAL = 1.0  # seg entre snapshots


def _get_metrics(request: Request) -> MetricsService:
    return request.app.state.metrics


@router.get("/metrics")
async def metrics(request: Request) -> dict:
    return await _get_metrics(request).snapshot()


@router.get("/metrics/stream")
async def metrics_stream(request: Request) -> StreamingResponse:
    metrics_service = _get_metrics(request)

    async def event_gen():
        while True:
            if await request.is_disconnected():
                break
            snapshot = await metrics_service.snapshot()
            yield f"data: {json.dumps(snapshot)}\n\n"
            await asyncio.sleep(SSE_INTERVAL)

    return StreamingResponse(
        event_gen(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )
