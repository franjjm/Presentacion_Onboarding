// Tipos espejo de los esquemas del backend (app/api/schemas.py).

export type Estado =
  | "pending"
  | "running"
  | "esperando_input"
  | "paused"
  | "completed"
  | "failed"
  | "cancelled";

export type Step =
  | "identity_verification"
  | "email_confirmation"
  | "phone_verification"
  | "document_upload"
  | "selfie_check"
  | "risk_scoring"
  | "account_creation"
  | "welcome_kit";

export interface Onboarding {
  id: string;
  cuit: string;
  estado: Estado;
  paso_actual: Step | null;
  pasos_habilitados: Step[];
  risk_score: number | null;
  risk_categoria: string | null;
  cbu: string | null;
  email: string | null;
  telefono: string | null;
  created_at: string | null;
  updated_at: string | null;
}

export interface OnboardingList {
  items: Onboarding[];
  total: number;
}

export interface Metrics {
  estados: Record<string, number>;
  funnel: { paso: string; completados: number }[];
  por_paso: {
    paso: string;
    intentos: number;
    fallidos: number;
    error_rate: number;
    avg_seg: number | null;
  }[];
  cola: { pending: number; running: number; dead: number };
  riesgo: Record<string, number>;
}

// Pasos opcionales que el usuario puede habilitar al iniciar (los obligatorios
// —risk_scoring, account_creation, welcome_kit— se agregan siempre en el backend).
export const OPTIONAL_STEPS: Step[] = [
  "identity_verification",
  "email_confirmation",
  "phone_verification",
  "document_upload",
  "selfie_check",
];

// Pasos de input que requieren un dato del usuario.
export const INPUT_STEPS: Step[] = [
  "email_confirmation",
  "phone_verification",
  "document_upload",
  "selfie_check",
];
