import { useEffect, useRef, useState } from "react";
import { getOnboarding, startOnboarding, submitInput } from "./api";
import { INPUT_STEPS, OPTIONAL_STEPS } from "./types";
import type { Onboarding, Step } from "./types";

const TERMINAL = new Set(["completed", "failed", "cancelled"]);

export function Flow() {
  const [cuit, setCuit] = useState("20123456789");
  const [pasos, setPasos] = useState<Set<Step>>(new Set());
  const [email, setEmail] = useState("franjuarez2013@gmail.com");
  const [telefono, setTelefono] = useState("1122334455");
  const [ob, setOb] = useState<Onboarding | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [inputVal, setInputVal] = useState("");
  const pollRef = useRef<number | null>(null);

  const togglePaso = (p: Step) => {
    setPasos((prev) => {
      const next = new Set(prev);
      next.has(p) ? next.delete(p) : next.add(p);
      return next;
    });
  };

  const iniciar = async () => {
    setError(null);
    try {
      const created = await startOnboarding({
        cuit,
        pasos_habilitados: [...pasos],
        email,
        telefono,
      });
      setOb(created);
    } catch (e) {
      setError((e as Error).message);
    }
  };

  // Estado en vivo: poll cada 1s hasta que llega a un estado terminal.
  useEffect(() => {
    if (!ob) return;
    if (pollRef.current) clearInterval(pollRef.current);
    pollRef.current = window.setInterval(async () => {
      try {
        const fresh = await getOnboarding(ob.id);
        setOb(fresh);
        if (TERMINAL.has(fresh.estado) && pollRef.current) {
          clearInterval(pollRef.current);
          pollRef.current = null;
        }
      } catch {
        /* ignore */
      }
    }, 1000);
    return () => {
      if (pollRef.current) clearInterval(pollRef.current);
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [ob?.id]);

  const enviarInput = async () => {
    if (!ob || !ob.paso_actual) return;
    setError(null);
    const paso = ob.paso_actual;
    const body: { paso: Step; email?: string; telefono?: string; codigo?: string } = { paso };
    if (paso === "email_confirmation") body.codigo = inputVal;
    if (paso === "phone_verification") body.telefono = inputVal || telefono;
    try {
      const fresh = await submitInput(ob.id, body);
      setOb(fresh);
      setInputVal("");
    } catch (e) {
      setError((e as Error).message);
    }
  };

  const inputLabel: Record<string, string> = {
    email_confirmation: "Ingresá el código que te enviamos por email",
    phone_verification: "Ingresá el código OTP",
    document_upload: "Subí la foto del DNI (mock)",
    selfie_check: "Sacate la selfie (mock)",
  };

  return (
    <div className="row" style={{ alignItems: "flex-start" }}>
      {/* Formulario de inicio */}
      <div className="card" style={{ flex: 1, minWidth: 300 }}>
        <h3>Iniciar onboarding</h3>
        <div style={{ display: "grid", gap: 10 }}>
          <label>
            CUIT
            <br />
            <input value={cuit} onChange={(e) => setCuit(e.target.value)} style={{ width: "100%" }} />
          </label>

          <div>
            <div className="muted" style={{ marginBottom: 6 }}>
              Pasos opcionales (los obligatorios se agregan solos):
            </div>
            <div style={{ display: "grid", gap: 4 }}>
              {OPTIONAL_STEPS.map((p) => (
                <label className="check" key={p}>
                  <input type="checkbox" checked={pasos.has(p)} onChange={() => togglePaso(p)} />
                  {p}
                </label>
              ))}
            </div>
          </div>

          <label>
            Email
            <br />
            <input value={email} onChange={(e) => setEmail(e.target.value)} style={{ width: "100%" }} />
          </label>
          <label>
            Teléfono
            <br />
            <input value={telefono} onChange={(e) => setTelefono(e.target.value)} style={{ width: "100%" }} />
          </label>

          <button className="btn" onClick={iniciar}>
            Iniciar
          </button>
          {error && <div className="err">{error}</div>}
        </div>
      </div>

      {/* Estado en vivo */}
      <div className="card" style={{ flex: 1, minWidth: 300 }}>
        <h3>Estado en vivo</h3>
        {!ob && <div className="muted">Iniciá un onboarding para ver su progreso.</div>}
        {ob && (
          <div style={{ display: "grid", gap: 8 }}>
            <div className="mono">{ob.id}</div>
            <div>
              Estado: <strong>{ob.estado}</strong>
            </div>
            <div>Paso actual: {ob.paso_actual ?? "—"}</div>
            <div>
              Riesgo: {ob.risk_score ?? "—"}{" "}
              {ob.risk_categoria ? `(${ob.risk_categoria})` : ""}
            </div>
            {ob.cbu && <div>CBU: <span className="mono">{ob.cbu}</span></div>}

            {ob.estado === "esperando_input" && ob.paso_actual && INPUT_STEPS.includes(ob.paso_actual) && (
              <div className="card" style={{ background: "#0f172a", marginTop: 8 }}>
                <div style={{ marginBottom: 8 }}>{inputLabel[ob.paso_actual]}</div>
                {(ob.paso_actual === "email_confirmation" || ob.paso_actual === "phone_verification") && (
                  <input
                    value={inputVal}
                    onChange={(e) => setInputVal(e.target.value)}
                    placeholder={ob.paso_actual === "phone_verification" ? "OTP" : "código de 6 dígitos"}
                    style={{ width: "100%", marginBottom: 8 }}
                  />
                )}
                <button className="btn" onClick={enviarInput}>
                  Enviar
                </button>
              </div>
            )}

            {ob.estado === "completed" && <div style={{ color: "#16a34a" }}>✅ Onboarding completado</div>}
            {ob.estado === "failed" && <div className="err">❌ Onboarding falló</div>}
          </div>
        )}
      </div>
    </div>
  );
}
