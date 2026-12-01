-- ============================================================================
-- Streaming - voos programados enriquecidos com a predicao de atraso
-- Origem  : topico anac-voos -> Dataflow (ramo de voos) -> API no Cloud Run
-- Destino : tf_anac.tb_anac_stream_voos_predicoes
-- ----------------------------------------------------------------------------
-- Um registro por evento de voo que obteve predicao. O evento traz so o que e
-- conhecido antes da decolagem (as 19 features de schemas/features.json e as
-- chaves do voo); o Dataflow acrescenta o que a API devolveu. Nenhum horario
-- real, situacao ou atraso entra aqui: o resultado real so e juntado depois,
-- na Gold de predicoes (sql/gold/create_procedure_reprocessar_predicoes.sql).
--
-- Gravada por streaming inserts, que podem duplicar um evento quando o
-- Dataflow repete um lote; a Gold deduplica por event_id.
-- Particionada pela data do evento: o monitoramento le so o dia corrente.
-- ============================================================================

CREATE TABLE IF NOT EXISTS `${PROJECT_ID}.tf_anac.tb_anac_stream_voos_predicoes`
(
  event_id               STRING    NOT NULL OPTIONS (description = "Identificador unico do evento (UUID gerado pelo simulador)"),
  event_ts               TIMESTAMP NOT NULL OPTIONS (description = "Instante em que o simulador gerou o evento"),
  publish_ts             TIMESTAMP          OPTIONS (description = "Instante de publicacao no Pub/Sub"),
  ingest_ts              TIMESTAMP NOT NULL OPTIONS (description = "Instante em que o Dataflow validou o evento"),

  -- chaves do voo (nao sao features)
  nr_voo                 STRING             OPTIONS (description = "Numero do voo"),
  dt_partida_prevista    DATETIME           OPTIONS (description = "Partida prevista, deslocada para o dia da simulacao (horario de Brasilia)"),
  dt_referencia_original DATE               OPTIONS (description = "Data de referencia do voo no historico (chave da Gold)"),
  dt_partida_prevista_original DATETIME     OPTIONS (description = "Partida prevista no historico, antes do deslocamento (chave da Gold)"),
  simulation_run_id      STRING             OPTIONS (description = "Execucao do simulador que gerou o evento"),

  -- features do contrato, exatamente como foram enviadas a API
  sg_empresa_icao        STRING,
  sg_icao_origem         STRING,
  sg_icao_destino        STRING,
  cd_tipo_linha          STRING,
  sg_equipamento_icao    STRING,
  dia_semana             STRING,
  mes                    STRING,
  nr_assentos_ofertados  INT64,
  hora_partida_prevista  INT64,
  duracao_prevista_min   INT64,
  clima_temperatura_c         FLOAT64,
  clima_umidade_relativa_pct  FLOAT64,
  clima_velocidade_vento_kmh  FLOAT64,
  clima_rajada_vento_kmh      FLOAT64,
  clima_visibilidade_m        FLOAT64,
  clima_pressao_hpa           FLOAT64,
  clima_cobertura_nuvens      STRING,
  clima_altura_nuvens_m       FLOAT64,
  clima_fenomenos             STRING,

  -- enriquecimento devolvido pela API
  prob_atraso            FLOAT64   NOT NULL OPTIONS (description = "P(partida > 15 min apos o previsto)"),
  nivel_risco            STRING             OPTIONS (description = "alto (>= 0,60), medio (>= 0,50) ou baixo"),
  modelo                 STRING             OPTIONS (description = "Modelo que serviu a predicao (vertex:<endpoint>)"),
  contrato_versao        INT64              OPTIONS (description = "Versao de schemas/features.json usada pela API"),
  predito_em             TIMESTAMP          OPTIONS (description = "Instante da predicao, carimbado pela API"),
  latencia_api_ms        FLOAT64            OPTIONS (description = "Tempo da chamada HTTP vista pelo Dataflow, com as repeticoes"),
  tentativas_api         INT64              OPTIONS (description = "Tentativas ate a API responder (1 = de primeira)")
)
PARTITION BY DATE(event_ts)
CLUSTER BY sg_empresa_icao, sg_icao_origem
OPTIONS (
  description = "STREAMING - voos programados enriquecidos em tempo real com a probabilidade de atraso devolvida pela API.",
  labels = [("camada", "streaming"), ("dominio", "vra"), ("uso", "inferencia")]
);
