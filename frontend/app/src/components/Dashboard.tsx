import { useEffect, useState } from "react";
import { fetchDashboard } from "../api/client";
import type { Alerta, DashboardResponse, HistoricoItem, NivelRisco, OrquestracaoWorkflow, SaudeFluxo } from "../types";

interface Props {
  historico: HistoricoItem[];
}

const FLUXO_LABELS: Record<string, string> = {
  metar: "METAR (meteorologia)",
  voos_predicoes: "Voos programados (predição)",
};

const RISCO_COR: Record<NivelRisco, string> = { alto: "#e5484d", medio: "#f5a623", baixo: "#2ecc71" };

function formatarRelativo(segundos: number | null): string {
  if (segundos === null) return "sem registro";
  if (segundos < 60) return `${Math.round(segundos)} s atrás`;
  if (segundos < 3600) return `${Math.round(segundos / 60)} min atrás`;
  return `${Math.round(segundos / 3600)} h atrás`;
}

function formatarHora(iso: string | null): string {
  if (!iso) return "—";
  return new Date(iso).toLocaleString("pt-BR");
}

export default function Dashboard({ historico }: Props) {
  const [dados, setDados] = useState<DashboardResponse | null>(null);
  const [carregando, setCarregando] = useState(false);
  const [erro, setErro] = useState<string | null>(null);

  function carregar(atualizar = false) {
    setCarregando(true);
    setErro(null);
    fetchDashboard(atualizar)
      .then(setDados)
      .catch((e: unknown) => setErro(e instanceof Error ? e.message : String(e)))
      .finally(() => setCarregando(false));
  }

  useEffect(() => {
    carregar();
  }, []);

  return (
    <div className="dashboard">
      <div className="dashboard-cabecalho">
        <p className="subtitulo">Lido direto do BigQuery, das mesmas views do monitoramento e do n8n</p>
        <button type="button" className="chip" onClick={() => carregar(true)} disabled={carregando}>
          {carregando ? "Atualizando…" : "Atualizar agora"}
        </button>
      </div>

      {erro && <div className="cartao banner-erro">Não foi possível carregar o dashboard: {erro}</div>}

      {dados && (
        <>
          <section className="cartao">
            <h3>Saúde do streaming (últimos 15 min)</h3>
            {dados.erros.saude_streaming ? (
              <p className="aviso">indisponível: {dados.erros.saude_streaming}</p>
            ) : dados.saude_streaming && dados.saude_streaming.length > 0 ? (
              <div className="grade-saude">
                {dados.saude_streaming.map((f) => (
                  <CartaoFluxo key={f.fluxo} fluxo={f} />
                ))}
              </div>
            ) : (
              <p className="meta">sem eventos nos últimos 15 minutos</p>
            )}
          </section>

          <section className="cartao">
            <h3>Qualidade do modelo (últimos 7 dias)</h3>
            {dados.erros.desempenho_modelo ? (
              <p className="aviso">indisponível: {dados.erros.desempenho_modelo}</p>
            ) : dados.desempenho_modelo ? (
              <DesempenhoModeloView d={dados.desempenho_modelo} />
            ) : (
              <p className="meta">sem predições reconciliadas com o resultado real ainda</p>
            )}
          </section>

          <section className="cartao">
            <h3>Orquestração — n8n (últimos 7 dias)</h3>
            {dados.erros.orquestracao ? (
              <p className="aviso">indisponível: {dados.erros.orquestracao}</p>
            ) : dados.orquestracao && dados.orquestracao.length > 0 ? (
              <TabelaOrquestracao linhas={dados.orquestracao} />
            ) : (
              <p className="meta">sem execuções registradas nos últimos 7 dias</p>
            )}

            <h4>Alertas (24 h)</h4>
            {dados.erros.alertas_24h ? (
              <p className="aviso">indisponível: {dados.erros.alertas_24h}</p>
            ) : dados.alertas_24h && dados.alertas_24h.length > 0 ? (
              <ListaAlertas alertas={dados.alertas_24h} />
            ) : (
              <p className="meta">nenhum alerta nas últimas 24 h</p>
            )}
          </section>

          <section className="cartao">
            <h3>Histórico desta sessão</h3>
            {historico.length === 0 ? (
              <p className="meta">nenhuma predição feita ainda nesta sessão — use o formulário</p>
            ) : (
              <HistoricoSessao itens={historico} />
            )}
          </section>
        </>
      )}
    </div>
  );
}

function CartaoFluxo({ fluxo }: { fluxo: SaudeFluxo }) {
  const ativo = fluxo.eventos_15min > 0;
  return (
    <div className="fluxo">
      <div className="fluxo-titulo">
        <span className="status-dot" style={{ background: ativo ? "#2ecc71" : "#5c6578" }} />
        <strong>{FLUXO_LABELS[fluxo.fluxo] ?? fluxo.fluxo}</strong>
      </div>
      <p className="meta">{fluxo.eventos_15min} evento(s) · último {formatarRelativo(fluxo.segundos_desde_ultimo)}</p>
      {(fluxo.latencia_api_p95_ms !== null || fluxo.lag_p95_s !== null) && (
        <p className="meta">
          {fluxo.latencia_api_p95_ms !== null && <>p95 API {fluxo.latencia_api_p95_ms.toFixed(0)} ms</>}
          {fluxo.latencia_api_p95_ms !== null && fluxo.lag_p95_s !== null && " · "}
          {fluxo.lag_p95_s !== null && <>lag p95 {fluxo.lag_p95_s.toFixed(1)} s</>}
          {!!fluxo.repeticoes_api && <> · {fluxo.repeticoes_api} com retry</>}
        </p>
      )}
    </div>
  );
}

function DesempenhoModeloView({ d }: { d: NonNullable<DashboardResponse["desempenho_modelo"]> }) {
  return (
    <div className="grade-desempenho">
      <Metrica rotulo="Voos reconciliados" valor={`${d.voos_reconciliados} / ${d.voos}`} />
      {d.acuracia_limiar_50 !== null && <Metrica rotulo="Acurácia (limiar 0,5)" valor={`${(d.acuracia_limiar_50 * 100).toFixed(1)}%`} />}
      {d.taxa_real_atraso !== null && <Metrica rotulo="Taxa real de atraso" valor={`${(d.taxa_real_atraso * 100).toFixed(1)}%`} />}
      {d.prob_media !== null && <Metrica rotulo="Probabilidade média prevista" valor={`${(d.prob_media * 100).toFixed(1)}%`} />}
      {d.brier !== null && <Metrica rotulo="Brier score" valor={d.brier.toFixed(4)} />}
      {d.latencia_api_p95_ms !== null && <Metrica rotulo="Latência API p95" valor={`${d.latencia_api_p95_ms.toFixed(0)} ms`} />}
      {d.lag_p95_s !== null && <Metrica rotulo="Lag publicação→predição p95" valor={`${d.lag_p95_s.toFixed(1)} s`} />}
    </div>
  );
}

function Metrica({ rotulo, valor }: { rotulo: string; valor: string }) {
  return (
    <div className="metrica">
      <span className="metrica-valor">{valor}</span>
      <span className="metrica-rotulo">{rotulo}</span>
    </div>
  );
}

function TabelaOrquestracao({ linhas }: { linhas: OrquestracaoWorkflow[] }) {
  return (
    <table className="tabela">
      <thead>
        <tr>
          <th>Workflow</th>
          <th>Execuções</th>
          <th>OK</th>
          <th>Falhas</th>
          <th>Erros</th>
          <th>Última execução</th>
        </tr>
      </thead>
      <tbody>
        {linhas.map((l) => (
          <tr key={l.workflow}>
            <td>{l.workflow}</td>
            <td>{l.execucoes}</td>
            <td>{l.ok}</td>
            <td style={l.falhas > 0 ? { color: "#f5a623" } : undefined}>{l.falhas}</td>
            <td style={l.erros > 0 ? { color: "#e5484d" } : undefined}>{l.erros}</td>
            <td>{formatarHora(l.ultima_execucao)}</td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}

function ListaAlertas({ alertas }: { alertas: Alerta[] }) {
  return (
    <ul className="alertas">
      {alertas.map((a, i) => (
        <li key={i}>
          <span className={a.status === "erro" ? "negativo" : "positivo"}>{a.status}</span>
          <span>{a.workflow}</span>
          <span className="meta">{formatarHora(a.executado_em)}</span>
          {a.mensagem && <span className="meta">{a.mensagem}</span>}
        </li>
      ))}
    </ul>
  );
}

function HistoricoSessao({ itens }: { itens: HistoricoItem[] }) {
  return (
    <ul className="historico">
      {[...itens].reverse().map((item, i) => (
        <li key={i}>
          <span className="badge" style={{ background: RISCO_COR[item.nivel_risco] }}>
            {(item.prob_atraso * 100).toFixed(1)}%
          </span>
          <span>{item.titulo}</span>
          <span className="meta">{formatarHora(item.horario)}</span>
        </li>
      ))}
    </ul>
  );
}
