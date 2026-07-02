"""Configuración de la aplicación, leída del entorno.

Mantiene en un solo lugar los parámetros operativos (DB, pool de workers,
defaults de retry/backoff). Los umbrales editables en runtime viven en la
tabla `config` de Postgres; acá sólo van los valores de arranque del proceso.
"""
from __future__ import annotations

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="APP_", env_file=".env", extra="ignore")

    # --- Postgres ---
    database_url: str = "postgresql://onboarding:onboarding@db:5432/onboarding"
    db_pool_min: int = 2
    db_pool_max: int = 20

    # --- Motor / workers ---
    run_workers: bool = True        # permite levantar un proceso API-only si hace falta
    worker_count: int = 8
    worker_idle_sleep: float = 0.5  # seg que duerme un worker si no hay jobs
    reaper_interval: float = 5.0    # cada cuánto el reaper revisa jobs colgados

    # --- Defaults de ejecución de pasos (overridables por `config` en DB) ---
    step_timeout: float = 30.0      # timeout por intento de paso
    max_intentos: int = 3
    backoff_base: float = 1.0       # seg
    backoff_factor: float = 2.0

    # --- Riesgo ---
    # Score alto = riesgo bajo; score bajo = riesgo alto.
    risk_threshold_low: int = 33    # score <= low  => categoría HIGH (riesgo alto)
    risk_threshold_high: int = 66   # score >= high => categoría LOW (riesgo bajo); medio en el medio

    # --- Alertas ---
    slack_webhook_url: str | None = None
    alert_interval: float = 10.0  # cada cuánto el scheduler evalúa las reglas

    # --- Email (Resend) ---
    # Sin API key, el paso email_confirmation cae a un mock que loguea el código.
    resend_api_key: str | None = None
    email_from: str = "onboarding@resend.dev"


settings = Settings()
