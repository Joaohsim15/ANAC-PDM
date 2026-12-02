import type { NivelRisco, PredictionResponse } from "../types";

interface Props {
  resultado: PredictionResponse | null;
  carregando: boolean;
  erro: string | null;
}

const CORES: Record<NivelRisco, string> = { alto: "#e5484d", medio: "#f5a623", baixo: "#2ecc71" };
const RISCO_TEXTO: Record<NivelRisco, string> = { alto: "risco alto", medio: "risco médio", baixo: "risco baixo" };

export default function ResultPanel({ resultado, carregando, erro }: Props) {
  if (erro) return <div className="cartao banner-erro">Não foi possível calcular a predição: {erro}</div>;
  if (carregando && !resultado) return <p className="carregando">Calculando predição…</p>;
  if (!resultado) return null;

  const pct = resultado.prob_atraso * 100;
  const cor = CORES[resultado.nivel_risco];

  return (
    <div className="cartao resultado">
      <div className="probabilidade">
        <strong style={{ color: cor }}>{pct.toFixed(1)}%</strong>
        <span>de probabilidade de atraso na partida (&gt; 15 min)</span>
        <span className="badge" style={{ background: cor }}>
          {RISCO_TEXTO[resultado.nivel_risco]}
        </span>
      </div>
      <div className="barra-fundo">
        <div className="barra-preenchida" style={{ width: `${pct}%`, background: cor }} />
      </div>
      <p className="meta">
        modelo {resultado.modelo} · contrato v{resultado.contrato_versao} · {resultado.latencia_ms.toFixed(0)} ms
      </p>
    </div>
  );
}
