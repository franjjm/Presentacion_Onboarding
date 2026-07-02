import { useState } from "react";
import "./styles.css";
import { Dashboard } from "./Dashboard";
import { Flow } from "./Flow";

type Tab = "flow" | "dashboard";

export function App() {
  const [tab, setTab] = useState<Tab>("dashboard");
  return (
    <>
      <nav className="tabs">
        <strong style={{ alignSelf: "center", marginRight: 12 }}>Onboarding Fintech</strong>
        <button className={tab === "dashboard" ? "active" : ""} onClick={() => setTab("dashboard")}>
          Dashboard
        </button>
        <button className={tab === "flow" ? "active" : ""} onClick={() => setTab("flow")}>
          Flujo de usuario
        </button>
      </nav>
      <div className="container">{tab === "dashboard" ? <Dashboard /> : <Flow />}</div>
    </>
  );
}
