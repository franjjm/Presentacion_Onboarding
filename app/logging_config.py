"""Logging estructurado en JSON.

Requisito de observabilidad: cada línea es un objeto JSON con
`correlation_id = onboarding_id` (+ paso, intento, job_id cuando aplica), para
poder trazar un onboarding de punta a punta grepeando por su id.

Los campos de contexto se pasan vía `extra=` y se mergean al objeto JSON.
"""
from __future__ import annotations

import json
import logging
import sys
from datetime import datetime, timezone

# Atributos estándar de LogRecord que NO queremos volcar crudos al JSON.
_RESERVED = set(
    logging.LogRecord("", 0, "", 0, "", (), None).__dict__.keys()
) | {"message", "asctime", "taskName"}


class JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        payload: dict = {
            "ts": datetime.now(timezone.utc).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "msg": record.getMessage(),
        }
        # Campos de contexto pasados por extra= (correlation_id, paso, etc.)
        for key, value in record.__dict__.items():
            if key not in _RESERVED:
                payload[key] = value
        if record.exc_info:
            payload["exc"] = self.formatException(record.exc_info)
        return json.dumps(payload, default=str, ensure_ascii=False)


def configure_logging(level: int = logging.INFO) -> None:
    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(JsonFormatter())
    root = logging.getLogger()
    root.handlers.clear()
    root.addHandler(handler)
    root.setLevel(level)
