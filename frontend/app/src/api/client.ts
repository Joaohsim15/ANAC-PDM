import type { Contract, DashboardResponse, Examples, ExplanationResponse, FlightPayload, PredictionResponse } from "../types";

// so chama o proprio BFF (same-origin): "/api/*". Nunca a anac-api direto.

async function parseJsonOuLancar<T>(resp: Response): Promise<T> {
  const corpo = await resp.json();
  if (!resp.ok) {
    const detail = (corpo as { detail?: unknown }).detail ?? corpo;
    throw new Error(typeof detail === "string" ? detail : JSON.stringify(detail));
  }
  return corpo as T;
}

export async function fetchSchema(): Promise<Contract> {
  return parseJsonOuLancar<Contract>(await fetch("/api/schema"));
}

export async function fetchExamples(): Promise<Examples> {
  return parseJsonOuLancar<Examples>(await fetch("/api/examples"));
}

export async function predict(payload: FlightPayload): Promise<PredictionResponse> {
  const resp = await fetch("/api/predict", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  return parseJsonOuLancar<PredictionResponse>(resp);
}

export async function explain(payload: FlightPayload): Promise<ExplanationResponse> {
  const resp = await fetch("/api/explain", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  return parseJsonOuLancar<ExplanationResponse>(resp);
}

export async function fetchDashboard(atualizar = false): Promise<DashboardResponse> {
  const url = atualizar ? "/api/dashboard?atualizar=true" : "/api/dashboard";
  return parseJsonOuLancar<DashboardResponse>(await fetch(url));
}
