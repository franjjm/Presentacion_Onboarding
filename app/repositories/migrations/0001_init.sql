-- 0001_init: esquema base del sistema de onboarding.
--
-- Decisiones clave:
--   * `jobs` es la cola: el motor toma trabajo con SELECT ... FOR UPDATE SKIP
--     LOCKED sobre esta tabla. El índice parcial único garantiza UN job vivo
--     por onboarding (no dos workers avanzando el mismo onboarding en paralelo).
--   * Estado siempre en la DB (nunca en memoria) => resiliencia: si el proceso
--     cae, la cola y el estado siguen acá y se reanudan.

-- gen_random_uuid() es core desde PG13.

-- ---------------------------------------------------------------------------
-- onboardings: el estado de cada onboarding.
-- ---------------------------------------------------------------------------
CREATE TABLE onboardings (
    id                 UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    cuit               TEXT NOT NULL,
    estado             TEXT NOT NULL DEFAULT 'pending',  -- pending|running|esperando_input|paused|completed|failed
    paso_actual        TEXT,                             -- Step en curso / próximo
    pasos_habilitados  JSONB NOT NULL DEFAULT '[]'::jsonb,
    risk_score         INT,
    risk_categoria     TEXT,                             -- low|medium|high (derivada)
    cbu                TEXT,                             -- cuenta creada (guard de idempotencia paso 7)
    email              TEXT,
    telefono           TEXT,
    metadata           JSONB NOT NULL DEFAULT '{}'::jsonb,
    created_at         TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at         TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX idx_onboardings_estado ON onboardings (estado);

-- ---------------------------------------------------------------------------
-- jobs: la cola de trabajo + base de resiliencia.
-- ---------------------------------------------------------------------------
CREATE TABLE jobs (
    id            UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    onboarding_id UUID NOT NULL REFERENCES onboardings(id) ON DELETE CASCADE,
    paso          TEXT NOT NULL,
    estado        TEXT NOT NULL DEFAULT 'pending',  -- pending|running|done|failed|dead
    intentos      INT NOT NULL DEFAULT 0,
    max_intentos  INT NOT NULL DEFAULT 3,
    run_at        TIMESTAMPTZ NOT NULL DEFAULT now(),  -- no elegible hasta esta hora (backoff)
    locked_until  TIMESTAMPTZ,                          -- vencido => worker muerto, lo recupera el reaper
    locked_by     TEXT,
    last_error    TEXT,
    created_at    TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at    TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- Selección eficiente del próximo job elegible.
CREATE INDEX idx_jobs_claim ON jobs (run_at) WHERE estado = 'pending';

-- UN solo job vivo por onboarding: evita doble avance del mismo onboarding.
CREATE UNIQUE INDEX uq_jobs_live_per_onboarding
    ON jobs (onboarding_id)
    WHERE estado IN ('pending', 'running');

-- ---------------------------------------------------------------------------
-- step_attempts: traza por intento (observabilidad + métricas).
-- ---------------------------------------------------------------------------
CREATE TABLE step_attempts (
    id            UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    onboarding_id UUID NOT NULL REFERENCES onboardings(id) ON DELETE CASCADE,
    paso          TEXT NOT NULL,
    intento       INT NOT NULL,
    estado        TEXT NOT NULL,  -- running|success|failed|waiting_input
    error         TEXT,
    iniciado      TIMESTAMPTZ NOT NULL DEFAULT now(),
    finalizado    TIMESTAMPTZ
);

CREATE INDEX idx_step_attempts_onboarding ON step_attempts (onboarding_id);
CREATE INDEX idx_step_attempts_paso_estado ON step_attempts (paso, estado);

-- ---------------------------------------------------------------------------
-- config: umbrales y parámetros editables en runtime.
-- ---------------------------------------------------------------------------
CREATE TABLE config (
    clave  TEXT PRIMARY KEY,
    valor  JSONB NOT NULL,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- ---------------------------------------------------------------------------
-- alert_rules: reglas de alerta con cooldown anti-spam.
-- ---------------------------------------------------------------------------
CREATE TABLE alert_rules (
    id            UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    tipo          TEXT NOT NULL,            -- ej: error_rate, dead_letter, high_risk_rate
    umbral        DOUBLE PRECISION NOT NULL,
    canal_slack   TEXT,
    cooldown_seg  INT NOT NULL DEFAULT 300,
    last_fired_at TIMESTAMPTZ,
    enabled       BOOLEAN NOT NULL DEFAULT TRUE
);
