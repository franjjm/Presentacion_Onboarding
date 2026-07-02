-- 0003_add_email_code: código de verificación del paso email_confirmation.
--
-- Se persiste (no se guarda en memoria) para que sobreviva caídas y para que
-- reintentar el paso reuse el mismo código (idempotencia, como cbu en paso 7).
-- El usuario lo recibe por mail (Resend) y lo devuelve por POST /input.
ALTER TABLE onboardings ADD COLUMN email_code TEXT;
