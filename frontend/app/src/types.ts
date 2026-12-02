// Tipos de resposta da anac-api/BFF: estaveis, podem ser hardcoded aqui. O
// contrato de 19 features NAO e hardcoded em lugar nenhum do frontend — vem
// sempre de GET /api/schema (schemas/features.json), fonte unica da verdade.

export interface FeatureSpec {
  name: string;
  type: "STRING" | "INT64" | "FLOAT64";
  description?: string;
  nullable?: boolean;
  enum?: string[];
  pattern?: string;
  minimum?: number;
  maximum?: number;
}

export interface Contract {
  version: number;
  description: string;
  label: string;
  forbidden_inputs: string[];
  features: FeatureSpec[];
}

export type FlightPayload = Record<string, string | number | null>;

export interface Example {
  titulo: string;
  voo: FlightPayload;
}

export type Examples = Record<string, Example>;

export type NivelRisco = "alto" | "medio" | "baixo";

export interface PredictionResponse {
  prob_atraso: number;
  nivel_risco: NivelRisco;
  modelo: string;
  contrato_versao: number;
  latencia_ms: number;
  predito_em: string;
}

export interface Atribuicao {
  feature: string;
  atribuicao: number;
}

export interface ExplanationResponse {
  prob_atraso: number;
  valor_base: number;
  atribuicoes: Atribuicao[];
  modelo: string;
  contrato_versao: number;
  latencia_ms: number;
  predito_em: string;
}

// GET /api/dashboard: le direto de views/tabelas do BigQuery (sql/orquestracao,
// sql/streaming, sql/gold). Qualquer campo pode faltar se a consulta falhar —
// ver DashboardResponse.erros.

export interface SaudeFluxo {
  fluxo: string;
  eventos_15min: number;
  ultimo_ingest: string | null;
  segundos_desde_ultimo: number | null;
  lag_p95_s: number | null;
  latencia_api_p95_ms: number | null;
  repeticoes_api: number | null;
}

export interface DesempenhoModelo {
  voos: number;
  voos_reconciliados: number;
  taxa_real_atraso: number | null;
  prob_media: number | null;
  acuracia_limiar_50: number | null;
  brier: number | null;
  latencia_api_p95_ms: number | null;
  lag_p95_s: number | null;
}

export interface OrquestracaoWorkflow {
  workflow: string;
  execucoes: number;
  ok: number;
  falhas: number;
  erros: number;
  ultima_execucao: string | null;
}

export interface Alerta {
  executado_em: string;
  workflow: string;
  status: string;
  mensagem: string | null;
}

export interface DashboardResponse {
  saude_streaming: SaudeFluxo[] | null;
  desempenho_modelo: DesempenhoModelo | null;
  orquestracao: OrquestracaoWorkflow[] | null;
  alertas_24h: Alerta[] | null;
  erros: Record<string, string>;
}

export interface HistoricoItem {
  titulo: string;
  horario: string;
  prob_atraso: number;
  nivel_risco: NivelRisco;
}
