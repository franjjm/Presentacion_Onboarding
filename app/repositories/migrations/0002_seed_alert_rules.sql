-- 0002: reglas de alerta por defecto.
-- canal_slack NULL => usa el webhook global (APP_SLACK_WEBHOOK_URL); si tampoco
-- hay webhook, la alerta queda en el log (NullNotifier).

INSERT INTO alert_rules (tipo, umbral, canal_slack, cooldown_seg, enabled) VALUES
    ('dead_letter',    1,    NULL, 300, TRUE),   -- >=1 job muerto
    ('error_rate',     0.20, NULL, 300, TRUE),   -- >=20% de error en un paso
    ('high_risk_rate', 0.50, NULL, 600, TRUE);   -- >=50% de alto riesgo
