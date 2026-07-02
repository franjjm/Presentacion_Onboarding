import type { Onboarding, OnboardingList, Step } from "./types";

async function jsonOrThrow(resp: Response) {
  if (!resp.ok) {
    let detail = resp.statusText;
    try {
      detail = (await resp.json()).detail ?? detail;
    } catch {
      /* ignore */
    }
    throw new Error(detail);
  }
  return resp.json();
}

export async function startOnboarding(body: {
  cuit: string;
  pasos_habilitados: Step[];
  email?: string | null;
  telefono?: string | null;
}): Promise<Onboarding> {
  const resp = await fetch("/onboardings", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
  return jsonOrThrow(resp);
}

export async function getOnboarding(id: string): Promise<Onboarding> {
  return jsonOrThrow(await fetch(`/onboardings/${id}`));
}

export async function listOnboardings(params: {
  estado?: string;
  limit?: number;
} = {}): Promise<OnboardingList> {
  const q = new URLSearchParams();
  if (params.estado) q.set("estado", params.estado);
  q.set("limit", String(params.limit ?? 50));
  return jsonOrThrow(await fetch(`/onboardings?${q.toString()}`));
}

export async function submitInput(
  id: string,
  body: { paso: Step; email?: string | null; telefono?: string | null; codigo?: string | null },
): Promise<Onboarding> {
  const resp = await fetch(`/onboardings/${id}/input`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
  return jsonOrThrow(resp);
}
