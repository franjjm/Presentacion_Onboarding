import { useEffect, useState } from "react";
import { listOnboardings } from "./api";
import type { Metrics, Onboarding } from "./types";

const ESTADOS = [
  "pending",
  "running",
  "esperando_input",
  "paused",
  "completed",
  "failed",
  "cancelled",
];

const ESTADO_COLOR: Record<string, string> = {
  pending: "#64748b",
  running: "#2563eb",
  esperando_input: "#d97706",
  paused: "#7c3aed",
  completed: "#16a34a",
  failed: "#dc2626",
  cancelled: "#475569",
};

export function Dashboard() {
  const [metrics, setMetrics] = useState<Metrics | null>(null);
  const [connected, setConnected] = useState(false);
  const [rows, setRows] = useState<Onboarding[]>([]);
  const [total, setTotal] = useState(0);
  const [filtro, setFiltro] = useState<string>("");

  // SSE: el requisito estrella — el dashboard se actualiza en tiempo real.
  useEffect(() => {
    const es = new EventSource("/metrics/stream");
    es.onopen = () => setConnected(true);
    es.onmessage = (ev) => setMetrics(JSON.parse(ev.data));
    es.onerror = () => setConnected(false);
    return () => es.close();
  }, []);

  // Tabla de onboardings recientes (pull cada 2s, con filtro por estado).
  useEffect(() => {
    let alive = true;
    const load = async () => {
      try {
        const r = await listOnboardings({ estado: filtro || undefined, limit: 25 });
        if (alive) {
          setRows(r.items);
          setTotal(r.total);
        }
      } catch {
        /* ignore */
      }
    };
    load();
    const t = setInterval(load, 2000);
    return () => {
      alive = false;
      clearInterval(t);
    };
  }, [filtro]);

  const funnelMax = Math.max(1, ...(metrics?.funnel.map((f) => f.completados) ?? [1]));

  return (
    <>
      <div className="live" style={{ marginBottom: 12 }}>
        <span className="dot" style={{ background: connected ? "#16a34a" : "#dc2626" }} />
        {connected ? "En vivo (SSE conectado)" : "Reconectando…"}
      </div>

      {/* Estados */}
      <div className="card">
        <h3>Estados</h3>
        <div className="row">
          {ESTADOS.map((e) => (
            <div className="stat" key={e}>
              <div className="n" style={{ color: ESTADO_COLOR[e] }}>
                {metrics?.estados[e] ?? 0}
              </div>
              <div className="l">{e}</div>
            </div>
          ))}
        </div>
      </div>

      <div className="row">
        {/* Cola */}
        <div className="card" style={{ flex: 1, minWidth: 240 }}>
          <h3>Cola de jobs</h3>
          <div className="row">
            <Stat n={metrics?.cola.pending} l="pending" />
            <Stat n={metrics?.cola.running} l="running" />
            <Stat n={metrics?.cola.dead} l="dead-letter" color="#dc2626" />
          </div>
        </div>
        {/* Riesgo */}
        <div className="card" style={{ flex: 1, minWidth: 240 }}>
          <h3>Mix de riesgo</h3>
          <div className="row">
            <Stat n={metrics?.riesgo.low} l="low" color="#16a34a" />
            <Stat n={metrics?.riesgo.medium} l="medium" color="#d97706" />
            <Stat n={metrics?.riesgo.high} l="high" color="#dc2626" />
          </div>
        </div>
      </div>

      {/* Funnel */}
      <div className="card">
        <h3>Funnel de conversión (pasos completados)</h3>
        {metrics?.funnel.map((f) => (
          <div key={f.paso} style={{ marginBottom: 8 }}>
            <div style={{ display: "flex", justifyContent: "space-between", fontSize: 13 }}>
              <span>{f.paso}</span>
              <span className="muted">{f.completados}</span>
            </div>
            <div className="bar-track">
              <div className="bar-fill" style={{ width: `${(f.completados / funnelMax) * 100}%` }} />
            </div>
          </div>
        ))}
      </div>

      {/* Error rate + tiempos por paso */}
      <div className="card">
        <h3>Tasa de error y tiempo promedio por paso</h3>
        <table>
          <thead>
            <tr>
              <th>Paso</th>
              <th>Intentos</th>
              <th>Fallidos</th>
              <th>Error rate</th>
              <th>Tiempo prom.</th>
            </tr>
          </thead>
          <tbody>
            {metrics?.por_paso.map((p) => (
              <tr key={p.paso}>
                <td>{p.paso}</td>
                <td>{p.intentos}</td>
                <td>{p.fallidos}</td>
                <td style={{ color: p.error_rate > 0 ? "#f87171" : undefined }}>
                  {(p.error_rate * 100).toFixed(1)}%
                </td>
                <td>{p.avg_seg != null ? `${(p.avg_seg * 1000).toFixed(0)} ms` : "—"}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>

      {/* Tabla de onboardings recientes */}
      <div className="card">
        <h3>
          Onboardings recientes <span className="muted">({total} total)</span>
        </h3>
        <div style={{ marginBottom: 10 }}>
          <select value={filtro} onChange={(e) => setFiltro(e.target.value)}>
            <option value="">todos los estados</option>
            {ESTADOS.map((e) => (
              <option key={e} value={e}>
                {e}
              </option>
            ))}
          </select>
        </div>
        <table>
          <thead>
            <tr>
              <th>ID</th>
              <th>CUIT</th>
              <th>Estado</th>
              <th>Paso actual</th>
              <th>Score</th>
              <th>Categoría</th>
            </tr>
          </thead>
          <tbody>
            {rows.map((o) => (
              <tr key={o.id}>
                <td className="mono">{o.id.slice(0, 8)}</td>
                <td>{o.cuit}</td>
                <td>
                  <span className="badge" style={{ background: ESTADO_COLOR[o.estado] }}>
                    {o.estado}
                  </span>
                </td>
                <td>{o.paso_actual ?? "—"}</td>
                <td>{o.risk_score ?? "—"}</td>
                <td>{o.risk_categoria ?? "—"}</td>
              </tr>
            ))}
            {rows.length === 0 && (
              <tr>
                <td colSpan={6} className="muted">
                  sin onboardings
                </td>
              </tr>
            )}
          </tbody>
        </table>
      </div>
    </>
  );
}

function Stat({ n, l, color }: { n?: number; l: string; color?: string }) {
  return (
    <div className="stat">
      <div className="n" style={{ color }}>
        {n ?? 0}
      </div>
      <div className="l">{l}</div>
    </div>
  );
}
