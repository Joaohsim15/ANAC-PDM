import type { ExplanationResponse } from "../types";

interface Props {
  explicacao: ExplanationResponse | null;
  carregando: boolean;
  erro: string | null;
}

export default function ExplanationList({ explicacao, carregando, erro }: Props) {
  if (erro) return <p className="aviso">Explicação indisponível: {erro}</p>;
  if (carregando && !explicacao) return <p className="carregando">Calculando explicação…</p>;
  if (!explicacao) return null;

  const maiorMagnitude = Math.max(...explicacao.atribuicoes.map((a) => Math.abs(a.atribuicao)), 0.0001);

  return (
    <div className="cartao explicacao">
      <h3>O que mais pesou nesta previsão</h3>
      <p className="meta">valor base do modelo: {(explicacao.valor_base * 100).toFixed(1)}%</p>
      <ul>
        {explicacao.atribuicoes.map((a) => {
          const positivo = a.atribuicao >= 0;
          const largura = (Math.abs(a.atribuicao) / maiorMagnitude) * 100;
          return (
            <li key={a.feature}>
              <div className="explicacao-linha">
                <span className="explicacao-feature">{a.feature}</span>
                <span className={positivo ? "positivo" : "negativo"}>
                  {positivo ? "+" : ""}
                  {(a.atribuicao * 100).toFixed(1)} p.p.
                </span>
              </div>
              <div className="explicacao-barra-fundo">
                <div
                  className={positivo ? "explicacao-barra positivo-bg" : "explicacao-barra negativo-bg"}
                  style={{ width: `${largura}%` }}
                />
              </div>
            </li>
          );
        })}
      </ul>
    </div>
  );
}
