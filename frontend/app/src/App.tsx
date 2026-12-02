import { useEffect, useState } from "react";
import { explain, fetchExamples, fetchSchema, predict } from "./api/client";
import Dashboard from "./components/Dashboard";
import ExampleSelector from "./components/ExampleSelector";
import ExplanationList from "./components/ExplanationList";
import FeatureForm from "./components/FeatureForm";
import ResultPanel from "./components/ResultPanel";
import type { Contract, Examples, ExplanationResponse, FlightPayload, HistoricoItem, PredictionResponse } from "./types";

type Pagina = "formulario" | "dashboard";

export default function App() {
  const [pagina, setPagina] = useState<Pagina>("formulario");

  const [contract, setContract] = useState<Contract | null>(null);
  const [examples, setExamples] = useState<Examples | null>(null);
  const [erroCarregamento, setErroCarregamento] = useState<string | null>(null);

  const [values, setValues] = useState<FlightPayload>({});
  const [carregando, setCarregando] = useState(false);
  const [resultado, setResultado] = useState<PredictionResponse | null>(null);
  const [explicacao, setExplicacao] = useState<ExplanationResponse | null>(null);
  const [erroPredict, setErroPredict] = useState<string | null>(null);
  const [erroExplain, setErroExplain] = useState<string | null>(null);
  const [historico, setHistorico] = useState<HistoricoItem[]>([]);

  useEffect(() => {
    Promise.all([fetchSchema(), fetchExamples()])
      .then(([contratoCarregado, exemplosCarregados]) => {
        setContract(contratoCarregado);
        setExamples(exemplosCarregados);
      })
      .catch((erro: unknown) => setErroCarregamento(erro instanceof Error ? erro.message : String(erro)));
  }, []);

  function onChange(name: string, value: string | number | null) {
    setValues((anterior) => ({ ...anterior, [name]: value }));
  }

  function selecionarExemplo(key: string) {
    if (!examples) return;
    setValues(examples[key].voo);
    setResultado(null);
    setExplicacao(null);
    setErroPredict(null);
    setErroExplain(null);
  }

  async function avaliar() {
    setCarregando(true);
    setResultado(null);
    setExplicacao(null);
    setErroPredict(null);
    setErroExplain(null);

    const [respostaPredict, respostaExplain] = await Promise.allSettled([predict(values), explain(values)]);

    if (respostaPredict.status === "fulfilled") {
      setResultado(respostaPredict.value);
      const titulo = [values.sg_empresa_icao, values.sg_icao_origem, values.sg_icao_destino]
        .filter(Boolean)
        .join(" ") || "voo sem identificação";
      setHistorico((anterior) => [
        ...anterior,
        {
          titulo,
          horario: respostaPredict.value.predito_em,
          prob_atraso: respostaPredict.value.prob_atraso,
          nivel_risco: respostaPredict.value.nivel_risco,
        },
      ]);
    } else {
      setErroPredict(mensagemDeErro(respostaPredict.reason));
    }

    if (respostaExplain.status === "fulfilled") {
      setExplicacao(respostaExplain.value);
    } else {
      setErroExplain(mensagemDeErro(respostaExplain.reason));
    }

    setCarregando(false);
  }

  if (erroCarregamento) {
    return (
      <main className="app">
        <div className="cartao banner-erro">Não foi possível carregar o formulário: {erroCarregamento}</div>
      </main>
    );
  }

  if (!contract || !examples) {
    return (
      <main className="app">
        <p className="carregando">Carregando…</p>
      </main>
    );
  }

  return (
    <main className="app">
      <header>
        <span className="selo">Trabalho Final · ANAC-PDM</span>
        <h1>Predição de atraso de partida</h1>
        <p className="subtitulo">Demonstração extra — fora do pipeline avaliado (n8n → Dataflow → BigQuery)</p>
      </header>

      <nav className="abas">
        <button type="button" className={pagina === "formulario" ? "aba ativa" : "aba"} onClick={() => setPagina("formulario")}>
          Formulário
        </button>
        <button type="button" className={pagina === "dashboard" ? "aba ativa" : "aba"} onClick={() => setPagina("dashboard")}>
          Dashboard
        </button>
      </nav>

      {pagina === "formulario" ? (
        <>
          <ExampleSelector examples={examples} onSelect={selecionarExemplo} />
          <FeatureForm contract={contract} values={values} onChange={onChange} />

          <button type="button" className="avaliar" onClick={avaliar} disabled={carregando}>
            {carregando ? "Avaliando…" : "Avaliar voo"}
          </button>

          <ResultPanel resultado={resultado} carregando={carregando} erro={erroPredict} />
          <ExplanationList explicacao={explicacao} carregando={carregando} erro={erroExplain} />
        </>
      ) : (
        <Dashboard historico={historico} />
      )}
    </main>
  );
}

function mensagemDeErro(motivo: unknown): string {
  return motivo instanceof Error ? motivo.message : String(motivo);
}
