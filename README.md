# Onboarding Fintech — Motor de onboarding masivo

Sistema que procesa **miles de onboardings concurrentes** a través de 8 pasos
secuenciales, resiliente a caídas, con dashboard en tiempo real y alertas a Slack.

> **Estado: completo.** Motor + API + dashboard en tiempo real + UI de flujo +
> alertas a Slack + email real (Resend) + 13 tests. Levanta con `docker compose up`.

## Cómo correr

```bash
docker compose up --build          # levanta Postgres + API (migra solo al arrancar)
# en otra terminal, carga de demostración (200 onboardings):
docker compose --profile seed up seed
```

- **Dashboard + flujo de usuario (React):** http://localhost:5173
- API: http://localhost:8000  · Docs: http://localhost:8000/docs
- `POST /onboardings` inicia uno y responde al instante.
- `GET /onboardings/{id}` consulta su estado.

## Arquitectura del sistema

Componentes y flujo de la información. La **cola es una tabla en Postgres**; los
**workers** (tareas asyncio) drenan esa cola; el **estado vive siempre en la DB**.

```mermaid
flowchart LR
    UI["React: UI de flujo"]
    DASH["React: Dashboard"]
    API["API REST - FastAPI"]
    WK["Workers asyncio N + reaper"]
    AL["AlertScheduler"]
    DB[("Postgres: onboardings, jobs, step_attempts, config, alert_rules")]
    EXT["Externos: RENAPER mock, Resend, Slack"]

    UI -->|POST iniciar / input| API
    DASH -->|GET metricas| API
    API -->|crea onboarding + encola job| DB
    API -.->|SSE tiempo real| DASH
    WK -->|claim SKIP LOCKED / avanza| DB
    WK -->|ejecuta pasos| EXT
    AL -->|lee metricas| DB
    AL -->|notifica| EXT
```

Flujo de un onboarding (request desacoplada del procesamiento):

```mermaid
sequenceDiagram
    actor U as Usuario
    participant API
    participant DB as Postgres
    participant W as Worker
    U->>API: POST /onboardings
    API->>DB: onboarding + primer job (1 transaccion)
    API-->>U: 201, responde al instante
    W->>DB: claim (FOR UPDATE SKIP LOCKED)
    W->>W: ejecuta el paso (timeout, idempotente)
    W->>DB: cierra job + encola el siguiente
    Note over W,DB: si falla, retry con backoff. Al agotar intentos, dead-letter
```

## Decisiones de diseño (el "por qué")

### Por qué la cola es una tabla en Postgres
La cola de jobs vive en la tabla `jobs`, no en Redis/Celery. Razones:
- **Una sola pieza de infraestructura.** El estado, la traza y la cola comparten
  base; no hay que sincronizar dos sistemas ni sumar un broker.
- **Atomicidad gratis.** "Ejecutar el paso + cerrar el job + encolar el siguiente"
  ocurre en **una transacción**. Si algo falla, no quedan estados a medias.
- **`SELECT … FOR UPDATE SKIP LOCKED`** da reparto de trabajo entre N workers sin
  que se pisen ni se bloqueen: cada worker toma un job distinto, atómicamente.

### Por qué el estado vive siempre en la DB (nunca en memoria)
Resiliencia. Si el proceso se cae a mitad de un onboarding, **no se pierde nada**:
los jobs `pending` siguen en la cola y un job `running` con `locked_until` vencido
es recuperado por el **reaper** y vuelto a `pending`. Al reiniciar, el sistema
reanuda solo. No hay thread-per-onboarding ni estado en RAM.

### Por qué un job = un paso (no un onboarding entero)
Un job es "avanzá este onboarding **un** paso". Consecuencias:
- Los **pasos de input** (mail, OTP, foto, selfie) no consumen workers: el worker
  hace el lado automático (mandar el mail/OTP), deja el onboarding en
  `esperando_input` y **suelta el job**. Miles esperando input → cero workers
  ocupados. Cuando llega el dato, la API encola el siguiente paso.
- El retry y el backoff son **por paso**, no por onboarding entero.

### Cómo se piensa la concurrencia
- N workers asyncio compiten por jobs con `SKIP LOCKED`.
- **Un solo job vivo por onboarding**, garantizado por un índice único parcial
  (`uq_jobs_live_per_onboarding`): nunca dos workers avanzan el mismo onboarding.
- **Idempotencia** por `(onboarding_id, paso)`: reintentar un paso no duplica
  efectos. Ej.: `account_creation` chequea si ya hay CBU antes de crear cuenta;
  `risk_scoring` es determinístico por CUIT.
- **Timeout por intento** (`asyncio.wait_for`) + **retry con backoff exponencial**
  configurable; al agotar intentos → **dead-letter** y onboarding `failed`.

## Modelo de datos
- `onboardings` — estado de cada onboarding (estado, paso_actual, cuit, riesgo, cbu…).
- `jobs` — la cola + base de resiliencia (estado, intentos, run_at, locked_until).
- `step_attempts` — traza por intento (observabilidad + métricas).
- `config` — umbrales editables en runtime.
- `alert_rules` — reglas de alerta con cooldown.

## Estructura del código (capas)
Dependencias hacia adentro: `api → services → repositories → models`.

```
app/
├── models/        dominio puro (Onboarding, Job, enums, RiskScore). Sin SQL ni I/O.
├── repositories/  único lugar que toca Postgres (pool, migraciones, JobQueue).
├── services/      lógica: OnboardingService, worker_loop, RiskScorer, step handlers.
└── api/           routers FastAPI. Capa fina, sin lógica.
```

## Configuración
Variables con prefijo `APP_` (ver `app/config.py` y `.env.example`): pool de DB,
`APP_WORKER_COUNT`, timeout y backoff por paso, umbrales de riesgo, webhook de
Slack (`APP_SLACK_WEBHOOK_URL`) y email real (`APP_RESEND_API_KEY`). Sin esas
claves, Slack y el email de confirmación caen a mock/log (igual de trazable).

## Roadmap (orden por ROI)
1. ✅ Esquema DB + migraciones.
2. ✅ Motor: worker_loop (claim → ejecutar con timeout → avanzar / retry / dead-letter), reaper.
3. ✅ API REST (iniciar/consultar/input/pausar/reanudar/reintentar/cancelar) + seed de carga.
4. ✅ Observabilidad: logs JSON con correlation_id + endpoint `/metrics` (funnel, error rate, tiempos, cola).
5. ✅ Tiempo real: SSE en `/metrics/stream` + dashboard React (funnel, error rate, tiempos, tabla filtrable).
6. ✅ UI de flujo de usuario (iniciar con pasos opcionales, estado en vivo, envío de inputs).
7. ✅ Alertas a Slack con cooldown (dead-letter, error rate, alto riesgo; reglas en `alert_rules`).
8. ✅ Tests de integración (retry, idempotencia, reanudación, dead-letter, reaper) + unitarios de alertas.
9. ✅ Diagrama de arquitectura (ver "Arquitectura del sistema" arriba).

### Alertas
`AlertScheduler` evalúa las reglas de `alert_rules` cada `APP_ALERT_INTERVAL` seg
contra las métricas y dispara a Slack con **cooldown** anti-spam. Reglas por
defecto: `dead_letter` (≥1 job muerto), `error_rate` (≥20% en un paso),
`high_risk_rate` (≥50% alto riesgo). Sin `APP_SLACK_WEBHOOK_URL`, la alerta queda
en el log (igual de trazable).

### Tests
```bash
# requiere un Postgres accesible (se saltean si no hay)
TEST_DATABASE_URL=postgresql://onboarding:onboarding@localhost:5432/onboarding pytest
```
